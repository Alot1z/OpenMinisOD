import Foundation

#if canImport(FoundationModels)
import FoundationModels
#endif

private let localLogger = AppLogger(category: "LocalProvider")

// MARK: - Errors

enum LocalProviderError: LocalizedError {
    case appleModelUnavailable(String)
    case modelNotDownloaded(String)
    case unsupportedEngine(String)

    var errorDescription: String? {
        switch self {
        case .appleModelUnavailable(let why):
            return "Apple Foundation Models is not available on this device: \(why)"
        case .modelNotDownloaded(let name):
            return "\(name) is not downloaded yet. Open the On-device provider and download it first."
        case .unsupportedEngine(let id):
            return "This on-device model has no usable engine: \(id)"
        }
    }
}

// MARK: - Apple Foundation Models runner (iOS 26+)

#if canImport(FoundationModels)
@available(iOS 26.0, *)
enum AppleFoundationRunner {
    static var isAvailable: Bool {
        if case .available = SystemLanguageModel.default.availability { return true }
        return false
    }

    static var availabilityDescription: String {
        switch SystemLanguageModel.default.availability {
        case .available:
            return "Available"
        case .unavailable(.deviceNotEligible):
            return "This device is not eligible (needs iPhone 15 Pro or newer)."
        case .unavailable(.appleIntelligenceNotEnabled):
            return "Turn on Apple Intelligence in Settings to use the system model."
        case .unavailable(.modelNotReady):
            return "The system model is still downloading. Try again later."
        case .unavailable:
            return "Unavailable on this device."
        @unknown default:
            return "Unavailable."
        }
    }

    /// Text-only generation. Foundation Models does not take a temperature
    /// above 1, so the value is clamped.
    static func generate(systemPrompt: String?, prompt: String, maxTokens: Int, temperature: Double?) async throws -> String {
        guard isAvailable else {
            throw LocalProviderError.appleModelUnavailable(availabilityDescription)
        }
        let session: LanguageModelSession
        if let systemPrompt, !systemPrompt.isEmpty {
            session = LanguageModelSession(instructions: systemPrompt)
        } else {
            session = LanguageModelSession()
        }
        let clampedTemperature = min(max(temperature ?? 0.7, 0.0), 1.0)
        let options = GenerationOptions(
            temperature: clampedTemperature,
            maximumResponseTokens: max(1, min(maxTokens, 2048))
        )
        let response = try await session.respond(to: prompt, options: options)
        return response.content
    }
}
#endif

/// Availability wrapper that compiles on every supported OS version.
enum AppleFoundationSupport {
    static var isAvailable: Bool {
        if #available(iOS 26.0, *) {
            #if canImport(FoundationModels)
            return AppleFoundationRunner.isAvailable
            #else
            return false
            #endif
        }
        return false
    }

    static var availabilityDescription: String {
        if #available(iOS 26.0, *) {
            #if canImport(FoundationModels)
            return AppleFoundationRunner.availabilityDescription
            #else
            return "Foundation Models framework is not in this SDK."
            #endif
        }
        return "Needs iOS 26 or newer."
    }

    static func generate(systemPrompt: String?, prompt: String, maxTokens: Int, temperature: Double?) async throws -> String {
        if #available(iOS 26.0, *) {
            #if canImport(FoundationModels)
            return try await AppleFoundationRunner.generate(
                systemPrompt: systemPrompt, prompt: prompt, maxTokens: maxTokens, temperature: temperature
            )
            #else
            throw LocalProviderError.unsupportedEngine("apple-foundation-models")
            #endif
        }
        throw LocalProviderError.appleModelUnavailable("Needs iOS 26 or newer.")
    }
}

// MARK: - Prompt flattening and the local tool-call protocol

enum LocalPrompt {
    struct Message {
        let role: String
        let content: String
    }

    /// Flatten simple chat messages. Images and audio are ignored: on-device
    /// models in this build are text only.
    static func fromLLM(_ messages: [LLMMessage], systemPrompt: String?) -> [Message] {
        var out: [Message] = []
        if let systemPrompt, !systemPrompt.isEmpty {
            out.append(Message(role: "system", content: systemPrompt))
        }
        for message in messages {
            out.append(Message(role: message.role == .user ? "user" : "assistant", content: message.content))
        }
        return out
    }

    /// Flatten agent history, including tool calls and tool results, into text.
    static func fromAgent(_ messages: [AgentMessage]) -> [Message] {
        var out: [Message] = []
        for message in messages {
            var lines: [String] = []
            for part in message.parts {
                switch part {
                case .text(let value):
                    lines.append(value)
                case .imageData:
                    lines.append("[image omitted: this on-device model is text only]")
                case .toolUse(let id, let name, let input, _):
                    let args = jsonString(input)
                    lines.append("[tool_call id=\(id) name=\(name)]\n\(args)\n[/tool_call]")
                case .toolResult(let id, let name, let content, let isError, _, _, _, _, _):
                    let status = isError ? "error" : "ok"
                    lines.append("[tool_result id=\(id) name=\(name) status=\(status)]\n\(content)\n[/tool_result]")
                }
            }
            let role = message.role == .user ? "user" : "assistant"
            if !lines.isEmpty {
                out.append(Message(role: role, content: lines.joined(separator: "\n")))
            }
        }
        return out
    }

    /// Appended to the system prompt when tools are offered. Small models are
    /// unreliable at native tool syntax, so the protocol is plain JSON text.
    static func toolInstructions(tools: [AgentToolDefinition]) -> String {
        guard !tools.isEmpty else { return "" }
        var descriptions: [String] = []
        for tool in tools {
            var properties: [String: Any] = [:]
            for (name, param) in tool.parameters {
                var schema: [String: Any] = ["type": param.type.rawValue, "description": param.description]
                if let values = param.enumValues, !values.isEmpty { schema["enum"] = values }
                if let nested = param.schema { schema = nested.jsonSchema() }
                properties[name] = schema
            }
            var definition: [String: Any] = [
                "name": tool.name,
                "description": tool.description,
                "parameters": ["type": "object", "properties": properties, "required": tool.required],
            ]
            if let order = tool.propertyOrdering { definition["propertyOrder"] = order }
            descriptions.append(jsonString(definition))
        }
        return """
        TOOLS
        You can call tools. To call one or more tools, reply with ONLY a JSON object and no other text:
        {"tool_calls":[{"name":"<tool name>","arguments":{<arguments>}}]}
        After the tool results arrive (as tool_result messages), continue. If no tool is needed, answer normally in plain text.
        Available tools (JSON Schema):
        \(descriptions.joined(separator: "\n"))
        END TOOLS
        """
    }

    static func jsonString(_ object: Any) -> String {
        guard JSONSerialization.isValidJSONObject(object),
              let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]),
              let text = String(data: data, encoding: .utf8)
        else { return "{}" }
        return text
    }
}

struct LocalParsedToolCall {
    let id: String
    let name: String
    let arguments: [String: Any]
}

enum LocalToolCallParser {
    /// Parse the JSON tool-call envelope from model output. Returns nil when the
    /// output is a normal text answer.
    static func parse(_ text: String) -> [LocalParsedToolCall]? {
        guard let start = text.firstIndex(of: "{"), let end = text.lastIndex(of: "}"), start < end else {
            return nil
        }
        let jsonText = String(text[start...end])
        guard let data = jsonText.data(using: .utf8),
              let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return nil
        }
        let rawCalls: [[String: Any]]
        if let calls = root["tool_calls"] as? [[String: Any]] {
            rawCalls = calls
        } else if let single = root["tool_call"] as? [String: Any] {
            rawCalls = [single]
        } else if root["name"] != nil {
            rawCalls = [root]
        } else {
            return nil
        }

        var parsed: [LocalParsedToolCall] = []
        for raw in rawCalls {
            let function = raw["function"] as? [String: Any]
            let name = (raw["name"] as? String) ?? (function?["name"] as? String) ?? ""
            guard !name.isEmpty else { continue }
            var arguments: [String: Any] = [:]
            let rawArgs = raw["arguments"] ?? function?["arguments"]
            if let dict = rawArgs as? [String: Any] {
                arguments = dict
            } else if let json = rawArgs as? String, let argData = json.data(using: .utf8),
                      let dict = try? JSONSerialization.jsonObject(with: argData) as? [String: Any] {
                arguments = dict
            }
            let id = (raw["id"] as? String) ?? "call_\(UUID().uuidString.prefix(8))"
            parsed.append(LocalParsedToolCall(id: id, name: name, arguments: arguments))
        }
        return parsed.isEmpty ? nil : parsed
    }
}

// MARK: - Engine resolution

enum LocalModelRuntime {
    /// Resolve the descriptor and, for GGUF, the engine for a model id.
    static func descriptor(for modelId: String) throws -> LocalModelDescriptor {
        guard let descriptor = LocalModelCatalog.descriptor(for: modelId) else {
            throw LocalEngineError.unsupportedModel(modelId)
        }
        return descriptor
    }

    static func llamaEngine(for descriptor: LocalModelDescriptor) throws -> LlamaEngine {
        let manager = LocalModelManager.shared
        guard let url = manager.installedURL(for: descriptor) else {
            throw LocalProviderError.modelNotDownloaded(descriptor.displayName)
        }
        return try LocalEngineCache.shared.engine(
            for: descriptor, path: url.path, contextTokens: descriptor.runtimeContextTokens
        )
    }
}

// MARK: - LLMProvider (non-agent path: titles, quick test, sub-tasks)

final class LocalProvider: LLMProvider {
    let name = "On-device"
    var model: LLMModel

    init(model: LLMModel) {
        self.model = model
    }

    func sendMessage(
        messages: [LLMMessage],
        systemPrompt: String?,
        maxTokens: Int,
        temperature: Double?
    ) async throws -> LLMResponse {
        let descriptor = try LocalModelRuntime.descriptor(for: model.id)
        let flattened = LocalPrompt.fromLLM(messages, systemPrompt: systemPrompt)

        switch descriptor.engine {
        case .appleFoundationModels:
            let prompt = flattened.filter { $0.role != "system" }.suffix(1).first?.content
                ?? flattened.map(\.content).joined(separator: "\n")
            let text = try await AppleFoundationSupport.generate(
                systemPrompt: systemPrompt, prompt: prompt, maxTokens: maxTokens, temperature: temperature
            )
            return LLMResponse(text: text, stopReason: "end_turn", usage: nil)

        case .llamaCpp:
            let engine = try LocalModelRuntime.llamaEngine(for: descriptor)
            let pairs = flattened.map { (role: $0.role, content: $0.content) }
            let result = try await Task.detached(priority: .userInitiated) {
                try engine.generate(
                    messages: pairs,
                    maxTokens: maxTokens,
                    temperature: temperature ?? 0.7,
                    onToken: { _ in }
                )
            }.value
            let usage = LLMUsage(
                inputTokens: result.promptTokens,
                outputTokens: result.outputTokens,
                cacheCreationInputTokens: nil,
                cacheReadInputTokens: nil
            )
            return LLMResponse(text: result.text, stopReason: "end_turn", usage: usage)
        }
    }

    func streamMessage(
        messages: [LLMMessage],
        systemPrompt: String?,
        maxTokens: Int,
        temperature: Double?
    ) async throws -> AsyncThrowingStream<LLMStreamChunk, Error> {
        let response = try await sendMessage(
            messages: messages, systemPrompt: systemPrompt, maxTokens: maxTokens, temperature: temperature
        )
        return AsyncThrowingStream { continuation in
            continuation.yield(.started)
            if !response.text.isEmpty { continuation.yield(.text(response.text)) }
            if let usage = response.usage { continuation.yield(.usage(usage)) }
            continuation.yield(.finished(stopReason: response.stopReason))
            continuation.finish()
        }
    }
}

// MARK: - AgentProvider (the agent loop)

final class LocalAgentProvider: AgentProvider {
    let name = "On-device"
    var model: LLMModel

    init(model: LLMModel) {
        self.model = model
    }

    var defaultMaxTokens: Int { 2048 }
    var responseIdleTimeout: TimeInterval { 300 }

    func echoesReasoningContent(thinkingLevel: ThinkingLevel) -> Bool { false }

    func streamAgentMessageClamped(
        messages: [AgentMessage],
        systemPrompt: String?,
        tools: [AgentToolDefinition],
        maxTokens: Int,
        thinkingLevel: ThinkingLevel
    ) async throws -> AsyncThrowingStream<AgentStreamEvent, Error> {
        let descriptor = try LocalModelRuntime.descriptor(for: model.id)
        let flattened = LocalPrompt.fromAgent(messages)
        let toolText = LocalPrompt.toolInstructions(tools: tools)
        let fullSystem: String = {
            var parts: [String] = []
            if let systemPrompt, !systemPrompt.isEmpty { parts.append(systemPrompt) }
            if !toolText.isEmpty { parts.append(toolText) }
            return parts.joined(separator: "\n\n")
        }()

        return AsyncThrowingStream { continuation in
            let task = Task.detached(priority: .userInitiated) {
                do {
                    var fullText = ""
                    switch descriptor.engine {
                    case .appleFoundationModels:
                        let prompt = flattened.map { "\($0.role): \($0.content)" }.joined(separator: "\n")
                        let text = try await AppleFoundationSupport.generate(
                            systemPrompt: fullSystem.isEmpty ? nil : fullSystem,
                            prompt: prompt,
                            maxTokens: maxTokens,
                            temperature: 0.7
                        )
                        fullText = text

                    case .llamaCpp:
                        let engine = try LocalModelRuntime.llamaEngine(for: descriptor)
                        var chat: [(role: String, content: String)] = []
                        if !fullSystem.isEmpty {
                            chat.append((role: "system", content: fullSystem))
                        }
                        for message in flattened {
                            chat.append((role: message.role, content: message.content))
                        }
                        // Stream visible text as it arrives, holding back once the
                        // answer looks like a tool-call JSON envelope.
                        var emittedCount = 0
                        var holdingForTool = false
                        let result = try engine.generate(
                            messages: chat,
                            maxTokens: maxTokens,
                            temperature: 0.7
                        ) { piece in
                            fullText += piece
                            if !holdingForTool {
                                let trimmed = fullText.trimmingCharacters(in: .whitespacesAndNewlines)
                                if trimmed.hasPrefix("{") {
                                    holdingForTool = true
                                } else {
                                    let visible = fullText
                                    if visible.count > emittedCount {
                                        let delta = String(visible.dropFirst(emittedCount))
                                        emittedCount = visible.count
                                        continuation.yield(.textDelta(delta))
                                    }
                                }
                            }
                        }
                        _ = result
                    }

                    if let calls = LocalToolCallParser.parse(fullText) {
                        for call in calls {
                            continuation.yield(.contentBlockStart(.toolUse(id: call.id, name: call.name)))
                            continuation.yield(.toolCallComplete(id: call.id, name: call.name, args: call.arguments, metadata: nil))
                        }
                        continuation.yield(.done(stopReason: .toolUse))
                    } else {
                        let trimmed = fullText.trimmingCharacters(in: .whitespacesAndNewlines)
                        if descriptor.engine == .appleFoundationModels || trimmed.hasPrefix("{") {
                            // Nothing was streamed yet for these paths.
                            if !fullText.isEmpty {
                                continuation.yield(.contentBlockStart(.text))
                                continuation.yield(.textDelta(fullText))
                            }
                        }
                        continuation.yield(.done(stopReason: .endTurn))
                    }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: LLMError.providerError(message: error.localizedDescription))
                }
            }
            continuation.onTermination = { termination in
                if case .cancelled = termination { task.cancel() }
                LocalEngineCache.shared.cancelCurrent()
            }
        }
    }
}
