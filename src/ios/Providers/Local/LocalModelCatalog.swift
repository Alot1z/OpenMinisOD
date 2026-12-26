import Foundation

// MARK: - On-device model catalog

/// Which runtime runs a local model.
///
/// - `appleFoundationModels`: Apple's built-in system model (iOS 26+, text only).
/// - `llamaCpp`: the in-app llama.cpp engine (GGUF files downloaded from Hugging Face).
enum LocalEngineKind: String, Codable, Sendable {
    case appleFoundationModels
    case llamaCpp
}

/// One entry in the on-device model list.
///
/// Every GGUF entry points at a public Hugging Face repository and one file in
/// it. The app downloads that file directly from `huggingface.co/<repo>/resolve/main/<file>`;
/// no other server or API key is involved.
struct LocalModelDescriptor: Identifiable, Hashable, Sendable {
    /// Stable id, also used as the `LLMModel.id` and as the download file name stem.
    let id: String
    /// Model family shown as the section header in the download list.
    let family: String
    let displayName: String
    let engine: LocalEngineKind
    /// Hugging Face repository, e.g. `ggml-org/gemma-3-1b-it-GGUF`. nil for the Apple model.
    let repo: String?
    /// GGUF file name inside `repo`. nil for the Apple model.
    let fileName: String?
    /// Required SHA-256 of the GGUF file (lowercase hex). nil only for the
    /// Apple system model, which is built into iOS and never downloaded.
    let sha256: String?
    /// Download size in bytes when known. nil = unknown (Apple system model).
    let sizeBytes: Int64?
    /// Context window the model was trained for. The runtime clamps this to a
    /// phone-friendly value (see `runtimeContextTokens`).
    let contextWindow: Int
    let maxOutputTokens: Int
    let license: String
    /// Short honest description shown under the model name.
    let notes: String

    /// Context actually requested from llama.cpp. Small models advertise huge
    /// windows, but KV cache on an 8 GB phone must stay modest.
    var runtimeContextTokens: Int { min(contextWindow, 8192) }

    var downloadURL: URL? {
        guard let repo, let fileName, let sha256, !sha256.isEmpty,
              let encodedRepo = repo.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed),
              let encodedFile = fileName.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed)
        else { return nil }
        return URL(string: "https://huggingface.co/\(encodedRepo)/resolve/main/\(encodedFile)")
    }

    /// Human-readable size, e.g. "806 MB". nil when unknown.
    var sizeText: String? {
        guard let sizeBytes else { return nil }
        return ByteCountFormatter.string(fromByteCount: sizeBytes, countStyle: .file)
    }

    /// The chat-facing model entry for this descriptor.
    var model: LLMModel {
        LLMModel(
            id: id,
            displayName: displayName,
            provider: "On-device",
            modalityOverride: .textOnly,
            contextWindow: runtimeContextTokens,
            maxOutputTokens: maxOutputTokens
        )
    }
}

enum LocalModelCatalog {
    /// Provider name used on every local `LLMModel`.
    static let providerName = "On-device"

    /// Apple's on-device Foundation Models model. Always "installed" when
    /// `SystemLanguageModel.default.availability == .available`.
    static let appleFoundation = LocalModelDescriptor(
        id: "apple-foundation-models",
        family: "Apple Foundation Models",
        displayName: "Apple Foundation Model (system)",
        engine: .appleFoundationModels,
        repo: nil,
        fileName: nil,
        sha256: nil,
        sizeBytes: nil,
        contextWindow: 4096,
        maxOutputTokens: 1024,
        license: "Apple Intelligence terms",
        notes: "Built into iOS 26+. Text generation only. Needs Apple Intelligence enabled and a supported iPhone (iPhone 15 Pro and newer)."
    )

    /// GGUF models. Sizes are the exact byte sizes reported by the Hugging
    /// Face API at the time of writing. Families follow Locally AI's list:
    /// Gemma, Qwen 3, LFM 2.5 / LFM 3, MiniCPM, SmolLM, Granite, Ministral,
    /// Dolphin Llama and PrismML Ternary Bonsai 2.
    static let ggufModels: [LocalModelDescriptor] = [
        LocalModelDescriptor(
            id: "gemma-3-1b-it-q4_k_m",
            family: "Gemma",
            displayName: "Gemma 3 1B Instruct (Q4_K_M)",
            engine: .llamaCpp,
            repo: "ggml-org/gemma-3-1b-it-GGUF",
            fileName: "gemma-3-1b-it-Q4_K_M.gguf",
            sha256: "8ccc5cd1f1b3602548715ae25a66ed73fd5dc68a210412eea643eb20eb75a135",
            sizeBytes: 806_058_240,
            contextWindow: 32_768,
            maxOutputTokens: 4096,
            license: "Gemma Terms of Use",
            notes: "Smallest Gemma 3. Fast on a phone; weak at multi-step agent work."
        ),
        LocalModelDescriptor(
            id: "gemma-3-4b-it-q4_k_m",
            family: "Gemma",
            displayName: "Gemma 3 4B Instruct (Q4_K_M)",
            engine: .llamaCpp,
            repo: "ggml-org/gemma-3-4b-it-GGUF",
            fileName: "gemma-3-4b-it-Q4_K_M.gguf",
            sha256: "882e8d2db44dc554fb0ea5077cb7e4bc49e7342a1f0da57901c0802ea21a0863",
            sizeBytes: 2_489_757_856,
            contextWindow: 131_072,
            maxOutputTokens: 4096,
            license: "Gemma Terms of Use",
            notes: "Better quality at ~2.5 GB. Tight on 8 GB devices with large context."
        ),
        LocalModelDescriptor(
            id: "qwen3-1.7b-q4_k_m",
            family: "Qwen 3",
            displayName: "Qwen3 1.7B (Q4_K_M)",
            engine: .llamaCpp,
            repo: "unsloth/Qwen3-1.7B-GGUF",
            fileName: "Qwen3-1.7B-Q4_K_M.gguf",
            sha256: "b139949c5bd74937ad8ed8c8cf3d9ffb1e99c866c823204dc42c0d91fa181897",
            sizeBytes: 1_107_409_472,
            contextWindow: 32_768,
            maxOutputTokens: 4096,
            license: "Apache 2.0",
            notes: "Small multilingual model. May emit thinking text by default."
        ),
        LocalModelDescriptor(
            id: "lfm2.5-1.2b-instruct-q4_k_m",
            family: "LFM 2.5",
            displayName: "LFM2.5 1.2B Instruct (Q4_K_M)",
            engine: .llamaCpp,
            repo: "LiquidAI/LFM2.5-1.2B-Instruct-GGUF",
            fileName: "LFM2.5-1.2B-Instruct-Q4_K_M.gguf",
            sha256: "b1b3de114215d9507409a662a501a631095a479a419584e8a2ded6304b19b4f5",
            sizeBytes: 730_895_168,
            contextWindow: 32_768,
            maxOutputTokens: 4096,
            license: "LFM Open License",
            notes: "Liquid AI hybrid model tuned for on-device speed."
        ),
        LocalModelDescriptor(
            id: "lfm3-1.7b-q4_k_m",
            family: "LFM 3",
            displayName: "LFM3 1.7B (Q4_K_M)",
            engine: .llamaCpp,
            repo: "LiquidAI/LFM3-1.7B-GGUF",
            fileName: "LFM3-1.7B-Q4_K_M.gguf",
            sha256: "3793e1e6e2266919d6e015287221b41100175a98eddaba92e111aed3b05c93c4",
            sizeBytes: 1_099_627_808,
            contextWindow: 32_768,
            maxOutputTokens: 4096,
            license: "LFM Open License",
            notes: "Liquid AI LFM3 line, 1.7B parameters."
        ),
        LocalModelDescriptor(
            id: "minicpm5-2b-q4_k_m",
            family: "MiniCPM",
            displayName: "MiniCPM5 2B (Q4_K_M)",
            engine: .llamaCpp,
            repo: "openbmb/MiniCPM5-2B-GGUF",
            fileName: "MiniCPM5-2B-Q4_K_M.gguf",
            sha256: "ec2d5801640099e97d8d7e8003ad4d81f336e757811f03a26173dddf386602fd",
            sizeBytes: 1_561_318_368,
            contextWindow: 32_768,
            maxOutputTokens: 4096,
            license: "MiniCPM Model License",
            notes: "MiniCPM 5 text model, 2B parameters."
        ),
        LocalModelDescriptor(
            id: "smollm3-3b-q4_k_m",
            family: "SmolLM",
            displayName: "SmolLM3 3B (Q4_K_M)",
            engine: .llamaCpp,
            repo: "ggml-org/SmolLM3-3B-GGUF",
            fileName: "SmolLM3-Q4_K_M.gguf",
            sha256: "8334b850b7bd46238c16b0c550df2138f0889bf433809008cc17a8b05761863e",
            sizeBytes: 1_915_305_312,
            contextWindow: 65_536,
            maxOutputTokens: 4096,
            license: "Apache 2.0",
            notes: "Hugging Face SmolLM3, 3B parameters."
        ),
        LocalModelDescriptor(
            id: "granite-4.0-micro-q4_k_m",
            family: "Granite",
            displayName: "Granite 4.0 Micro (Q4_K_M)",
            engine: .llamaCpp,
            repo: "ibm-granite/granite-4.0-micro-GGUF",
            fileName: "granite-4.0-micro-Q4_K_M.gguf",
            sha256: "97c417dcc0534b0737c74016fb2af083cb17c3b51eaac621192d23961b7024eb",
            sizeBytes: 2_099_502_528,
            contextWindow: 131_072,
            maxOutputTokens: 4096,
            license: "Apache 2.0",
            notes: "IBM Granite 4.0 Micro, ~3B parameters."
        ),
        LocalModelDescriptor(
            id: "ministral-3-3b-instruct-q4_k_m",
            family: "Ministral",
            displayName: "Ministral 3 3B Instruct 2512 (Q4_K_M)",
            engine: .llamaCpp,
            repo: "mistralai/Ministral-3-3B-Instruct-2512-GGUF",
            fileName: "Ministral-3-3B-Instruct-2512-Q4_K_M.gguf",
            sha256: "9ed150d4367e68df0ac8e1540f6ddc65b42d0ee26378329d1ecbca60f93fc5f8",
            sizeBytes: 2_147_023_008,
            contextWindow: 32_768,
            maxOutputTokens: 4096,
            license: "Apache 2.0",
            notes: "Mistral AI small model, instruction tuned."
        ),
        LocalModelDescriptor(
            id: "dolphin3.0-llama3.2-3b-q4_k_m",
            family: "Dolphin Llama",
            displayName: "Dolphin 3.0 Llama 3.2 3B (Q4_K_M)",
            engine: .llamaCpp,
            repo: "bartowski/Dolphin3.0-Llama3.2-3B-GGUF",
            fileName: "Dolphin3.0-Llama3.2-3B-Q4_K_M.gguf",
            sha256: "5d6d02eeefa1ab5dbf23f97afdf5c2c95ad3d946dc3b6e9ab72e6c1637d54177",
            sizeBytes: 2_019_382_400,
            contextWindow: 131_072,
            maxOutputTokens: 4096,
            license: "Llama 3.2 Community License",
            notes: "Community fine-tune of Llama 3.2 3B (uncensored variant)."
        ),
        LocalModelDescriptor(
            id: "ternary-bonsai-2-2b-q2_0",
            family: "PrismML Ternary Bonsai 2",
            displayName: "Ternary Bonsai 2 2B (Q2_0, ternary weights)",
            engine: .llamaCpp,
            repo: "prism-ml/Ternary-Bonsai-2-2B-gguf",
            fileName: "Ternary-Bonsai-2-2B-Q2_0.gguf",
            sha256: "c2893fa6f951daee8b7263d5f49b455e57989ef56417a22125b03566dc560650",
            sizeBytes: 546_689_504,
            contextWindow: 262_144,
            maxOutputTokens: 4096,
            license: "Apache 2.0",
            notes: "Ternary (-1/0/+1) 1.58-bit weight model packed as Q2_0. Upstream llama.cpp reads Q2_0; the denser PTQ1_0 / PQ2_0 packs need the PrismML fork and are not offered here."
        ),
    ]

    static let all: [LocalModelDescriptor] = [appleFoundation] + ggufModels

    static func descriptor(for modelId: String) -> LocalModelDescriptor? {
        all.first { $0.id == modelId }
    }

    /// All on-device models as `LLMModel` entries for the provider's model list.
    static let allLLMModels: [LLMModel] = all.map(\.model)
}
