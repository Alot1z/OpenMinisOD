import Foundation
import LlamaSwift

/// Errors from the in-app llama.cpp engine.
///
/// Messages are written for the user, not for a log: they say what failed and
/// what to try next (usually: close apps, or pick a smaller model).
enum LocalEngineError: LocalizedError {
    case modelFileMissing
    case modelLoadFailed
    case contextCreateFailed
    case tokenizeFailed
    case decodeFailed(Int32)
    case busy
    case unsupportedModel(String)

    var errorDescription: String? {
        switch self {
        case .modelFileMissing:
            return "The model file is not downloaded yet. Download it in the On-device provider settings."
        case .modelLoadFailed:
            return "Could not load the model. The iPhone may be low on memory. Close other apps, or pick a smaller model."
        case .contextCreateFailed:
            return "Could not create the model context. The iPhone may be low on memory. Close other apps, or pick a smaller model."
        case .tokenizeFailed:
            return "Could not read the prompt. Try a shorter message."
        case .decodeFailed(let code):
            return "The model stopped with an error (code \(code)). This can happen when the iPhone is low on memory. Try again, or pick a smaller model."
        case .busy:
            return "The model is still answering another request. Wait for it to finish, then try again."
        case .unsupportedModel(let id):
            return "Unknown on-device model: \(id)"
        }
    }
}

/// Thin Swift wrapper around llama.cpp (LlamaSwift package, GGUF files).
///
/// The engine is intentionally small: load one model, apply the model's chat
/// template to a list of messages, prefill, and sample tokens while reporting
/// each piece of text through a callback. It is text-only.
final class LlamaEngine {
    private let model: OpaquePointer
    private let context: OpaquePointer
    private let vocab: OpaquePointer
    private let template: UnsafePointer<CChar>?
    let contextTokens: Int

    private let stateLock = NSLock()
    private var cancelled = false
    private var generating = false

    private static let backendInit: Void = {
        llama_backend_init()
    }()

    init(modelPath: String, contextTokens: Int) throws {
        guard FileManager.default.fileExists(atPath: modelPath) else {
            throw LocalEngineError.modelFileMissing
        }
        _ = Self.backendInit

        var modelParams = llama_model_default_params()
        // Offload every layer to Metal when the binary has the GPU backend.
        modelParams.n_gpu_layers = -1
        guard let loadedModel = llama_model_load_from_file(modelPath, modelParams) else {
            throw LocalEngineError.modelLoadFailed
        }
        guard let loadedVocab = llama_model_get_vocab(loadedModel) else {
            llama_model_free(loadedModel)
            throw LocalEngineError.modelLoadFailed
        }

        var contextParams = llama_context_default_params()
        let ctxSize = UInt32(max(512, contextTokens))
        contextParams.n_ctx = ctxSize
        contextParams.n_batch = 256
        contextParams.n_threads = Int32(max(2, min(4, ProcessInfo.processInfo.activeProcessorCount)))
        contextParams.n_threads_batch = contextParams.n_threads
        guard let loadedContext = llama_init_from_model(loadedModel, contextParams) else {
            llama_model_free(loadedModel)
            throw LocalEngineError.contextCreateFailed
        }

        self.model = loadedModel
        self.vocab = loadedVocab
        self.context = loadedContext
        self.template = llama_model_chat_template(loadedModel, nil)
        self.contextTokens = Int(ctxSize)
    }

    deinit {
        llama_free(context)
        llama_model_free(model)
    }

    /// Ask the running generation to stop at the next token.
    func cancel() {
        stateLock.lock()
        cancelled = true
        stateLock.unlock()
    }

    private func isCancelled() -> Bool {
        stateLock.lock()
        let value = cancelled
        stateLock.unlock()
        return value
    }

    // MARK: - Generation

    /// Run one generation.
    ///
    /// - Parameters:
    ///   - messages: (role, content) pairs. Roles are "system", "user" or "assistant".
    ///   - maxTokens: maximum new tokens.
    ///   - temperature: sampling temperature. 0 or less = greedy.
    ///   - onToken: called for each decoded text piece. May be called on a background thread.
    /// - Returns: the full generated text plus token counts.
    func generate(
        messages: [(role: String, content: String)],
        maxTokens: Int,
        temperature: Double,
        onToken: (String) -> Void
    ) throws -> (text: String, promptTokens: Int, outputTokens: Int) {
        // One generation at a time per loaded model: two at once would share
        // one KV cache and corrupt each other.
        stateLock.lock()
        if generating {
            stateLock.unlock()
            throw LocalEngineError.busy
        }
        generating = true
        cancelled = false
        stateLock.unlock()
        defer {
            stateLock.lock()
            generating = false
            cancelled = false
            stateLock.unlock()
        }

        let outputLimit = max(1, min(maxTokens, min(2048, max(16, contextTokens / 2))))
        let maxPromptTokens = max(16, contextTokens - outputLimit - 8)

        // Render, then drop the OLDEST non-system messages until the prompt
        // fits. The system prompt carries the agent rules and the tool list,
        // so it must survive trimming.
        var working = messages
        var prompt = renderPrompt(working)
        var promptTokens = tokenize(prompt)
        while promptTokens.count > maxPromptTokens,
              working.count > 1,
              let dropIndex = working.firstIndex(where: { $0.role != "system" }) {
            working.remove(at: dropIndex)
            prompt = renderPrompt(working)
            promptTokens = tokenize(prompt)
        }
        guard !promptTokens.isEmpty else { throw LocalEngineError.tokenizeFailed }
        if promptTokens.count > maxPromptTokens {
            // A single message is longer than the whole window: keep its tail.
            promptTokens = Array(promptTokens.suffix(maxPromptTokens))
        }

        // Fresh KV cache for every request: the full history is always sent.
        llama_memory_clear(llama_get_memory(context), true)

        // Prefill in batches that fit n_batch.
        let chunkSize = 256
        var index = 0
        while index < promptTokens.count {
            if isCancelled() { break }
            let end = min(index + chunkSize, promptTokens.count)
            var chunk = Array(promptTokens[index..<end])
            let rc = chunk.withUnsafeMutableBufferPointer { buffer -> Int32 in
                llama_decode(context, llama_batch_get_one(buffer.baseAddress, Int32(buffer.count)))
            }
            if rc != 0 { throw LocalEngineError.decodeFailed(rc) }
            index = end
        }

        guard let sampler = makeSampler(temperature: temperature) else {
            throw LocalEngineError.decodeFailed(-1)
        }
        defer { llama_sampler_free(sampler) }

        var text = ""
        var generated = 0
        while generated < outputLimit {
            if isCancelled() || Task.isCancelled { break }
            let token = llama_sampler_sample(sampler, context, -1)
            if llama_vocab_is_eog(vocab, token) { break }
            llama_sampler_accept(sampler, token)
            generated += 1

            var piece = [CChar](repeating: 0, count: 256)
            var pieceLength = llama_token_to_piece(vocab, token, &piece, Int32(piece.count), 0, false)
            if pieceLength < 0 {
                piece = [CChar](repeating: 0, count: Int(-pieceLength))
                pieceLength = llama_token_to_piece(vocab, token, &piece, Int32(piece.count), 0, false)
            }
            if pieceLength > 0 {
                let bytes = piece.prefix(Int(pieceLength)).map { UInt8(bitPattern: $0) }
                let string = String(decoding: bytes, as: UTF8.self)
                if !string.isEmpty {
                    text += string
                    onToken(string)
                }
            }

            var next = token
            let rc = withUnsafeMutablePointer(to: &next) { pointer -> Int32 in
                llama_decode(context, llama_batch_get_one(pointer, 1))
            }
            if rc != 0 { break }
        }

        return (text, promptTokens.count, generated)
    }

    // MARK: - Prompt

    private func renderPrompt(_ messages: [(role: String, content: String)]) -> String {
        if let template, let rendered = applyChatTemplate(template, messages: messages) {
            return rendered
        }
        // Minimal fallback when a model ships no usable template.
        var out = ""
        for message in messages {
            out += "<|im_start|>\(message.role)\n\(message.content)<|im_end|>\n"
        }
        out += "<|im_start|>assistant\n"
        return out
    }

    private func applyChatTemplate(_ template: UnsafePointer<CChar>, messages: [(role: String, content: String)]) -> String? {
        guard !messages.isEmpty else { return nil }
        var cRoles: [UnsafeMutablePointer<CChar>?] = []
        var cContents: [UnsafeMutablePointer<CChar>?] = []
        defer {
            for pointer in cRoles { free(pointer) }
            for pointer in cContents { free(pointer) }
        }
        var cMessages: [llama_chat_message] = []
        for message in messages {
            guard let role = strdup(message.role), let content = strdup(message.content) else { continue }
            cRoles.append(role)
            cContents.append(content)
            cMessages.append(llama_chat_message(role: UnsafePointer(role), content: UnsafePointer(content)))
        }
        guard cMessages.count == messages.count else { return nil }

        var needed = llama_chat_apply_template(
            template, &cMessages, cMessages.count, true, nil, 0
        )
        if needed <= 0 { return nil }
        var buffer = [CChar](repeating: 0, count: Int(needed) + 1)
        needed = buffer.withUnsafeMutableBufferPointer { ptr -> Int32 in
            llama_chat_apply_template(template, &cMessages, cMessages.count, true, ptr.baseAddress, Int32(ptr.count))
        }
        guard needed > 0 else { return nil }
        let bytes = buffer.prefix(Int(min(needed, Int32(buffer.count)))).map { UInt8(bitPattern: $0) }
        return String(decoding: bytes, as: UTF8.self)
    }

    // MARK: - Tokenizer

    private func tokenize(_ text: String) -> [llama_token] {
        text.withCString { cString -> [llama_token] in
            let length = Int32(strlen(cString))
            let needed = llama_tokenize(vocab, cString, length, nil, 0, true, true)
            let count = Int(needed < 0 ? -needed : needed)
            guard count > 0 else { return [] }
            var tokens = [llama_token](repeating: 0, count: count)
            let written = llama_tokenize(vocab, cString, length, &tokens, Int32(count), true, true)
            guard written > 0 else { return [] }
            return Array(tokens.prefix(Int(written)))
        }
    }

    // MARK: - Sampler

    private func makeSampler(temperature: Double) -> UnsafeMutablePointer<llama_sampler>? {
        let params = llama_sampler_chain_default_params()
        guard let chain = llama_sampler_chain_init(params) else { return nil }
        if temperature <= 0.01 {
            llama_sampler_chain_add(chain, llama_sampler_init_greedy())
        } else {
            llama_sampler_chain_add(chain, llama_sampler_init_top_k(40))
            llama_sampler_chain_add(chain, llama_sampler_init_top_p(0.95, 1))
            llama_sampler_chain_add(chain, llama_sampler_init_temp(Float(temperature)))
            llama_sampler_chain_add(chain, llama_sampler_init_dist(UInt32.random(in: 0...UInt32.max)))
        }
        return chain
    }
}

/// Keeps one loaded engine alive at a time so consecutive turns do not reload
/// the model, while switching models frees the old one first.
final class LocalEngineCache {
    static let shared = LocalEngineCache()
    private let lock = NSLock()
    private var current: (id: String, path: String, engine: LlamaEngine)?

    private init() {}

    func engine(for descriptor: LocalModelDescriptor, path: String, contextTokens: Int) throws -> LlamaEngine {
        lock.lock()
        defer { lock.unlock() }
        if let current, current.id == descriptor.id, current.path == path {
            return current.engine
        }
        // Dropping the old tuple frees its context and weights when no
        // generation is still holding the engine.
        current = nil
        let engine = try LlamaEngine(modelPath: path, contextTokens: contextTokens)
        current = (descriptor.id, path, engine)
        return engine
    }

    /// Stop the running generation (if any).
    func cancelCurrent() {
        lock.lock()
        let engine = current?.engine
        lock.unlock()
        engine?.cancel()
    }

    /// Id of the model currently loaded in memory, if any.
    var loadedModelID: String? {
        lock.lock()
        defer { lock.unlock() }
        return current?.id
    }

    /// Drop one loaded model from memory (used when its file is deleted).
    func unload(modelID: String) {
        lock.lock()
        let engine = current?.id == modelID ? current?.engine : nil
        if current?.id == modelID { current = nil }
        lock.unlock()
        engine?.cancel()
    }

    /// Stop any generation and free the loaded model's memory.
    func unloadAll() {
        lock.lock()
        let engine = current?.engine
        current = nil
        lock.unlock()
        engine?.cancel()
    }
}
