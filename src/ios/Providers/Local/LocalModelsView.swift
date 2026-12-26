import SwiftUI

/// On-device model list and download manager. Shown inside the provider
/// detail screen for the On-device provider.
struct LocalModelsSection: View {
    @ObservedObject private var manager = LocalModelManager.shared

    var body: some View {
        Section {
            ForEach(groupedFamilies) { group in
                ForEach(group.models) { descriptor in
                    LocalModelRow(descriptor: descriptor)
                }
            }
        } header: {
            Text("On-device Models")
        } footer: {
            VStack(alignment: .leading, spacing: 6) {
                Text("Models download directly from Hugging Face and run on this iPhone. No API key and no cloud provider are used.")
                Text("After a model is installed, pick it in the chat model picker. Only one installed model stays in memory at a time. Tap Unload to free memory when you are done.")
                Text("Small 1B to 4B models can be slow or weak at multi-step agent work. They are better for chat, summaries and simple tasks. If a tool call fails, try a larger model or a cloud provider.")
                Text("Apple Foundation Models is built into iOS 26+ and needs Apple Intelligence enabled.")
            }
        }
    }

    private var groupedFamilies: [LocalModelFamilyGroup] {
        var order: [String] = []
        var map: [String: [LocalModelDescriptor]] = [:]
        for descriptor in LocalModelCatalog.all {
            if map[descriptor.family] == nil {
                order.append(descriptor.family)
                map[descriptor.family] = []
            }
            map[descriptor.family]?.append(descriptor)
        }
        return order.compactMap { family in
            guard let models = map[family] else { return nil }
            return LocalModelFamilyGroup(id: family, models: models)
        }
    }
}

private struct LocalModelFamilyGroup: Identifiable {
    let id: String
    let models: [LocalModelDescriptor]
}

private struct LocalModelRow: View {
    let descriptor: LocalModelDescriptor
    @ObservedObject private var manager = LocalModelManager.shared
    @State private var isExpanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .center, spacing: 10) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(descriptor.displayName)
                        .font(.body.weight(.medium))
                    HStack(spacing: 6) {
                        if let size = descriptor.sizeText {
                            Text(size)
                        } else {
                            Text("System model")
                        }
                        Text("·")
                        Text(descriptor.license)
                    }
                    .font(.caption)
                    .foregroundStyle(.secondary)
                }
                Spacer()
                actionControl
            }

            if isDownloading {
                ProgressView(value: manager.progress[descriptor.id] ?? 0)
                    .progressViewStyle(.linear)
                Text("\(Int((manager.progress[descriptor.id] ?? 0) * 100))%")
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }

            if let error = manager.errors[descriptor.id] {
                Text(error)
                    .font(.caption)
                    .foregroundStyle(.red)
            }

            if descriptor.engine == .appleFoundationModels {
                Text(AppleFoundationSupport.isAvailable ? "Available" : AppleFoundationSupport.availabilityDescription)
                    .font(.caption)
                    .foregroundStyle(AppleFoundationSupport.isAvailable ? .green : .orange)
            }

            if manager.isLoaded(descriptor) {
                Text("Loaded in memory · runs on this iPhone")
                    .font(.caption)
                    .foregroundStyle(.teal)
            }

            Button {
                isExpanded.toggle()
            } label: {
                Text(isExpanded ? "Less" : "Details")
                    .font(.caption)
            }
            .buttonStyle(.plain)
            .foregroundStyle(.secondary)

            if isExpanded {
                Text(descriptor.notes)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                if let repo = descriptor.repo {
                    Text("Hugging Face: \(repo)/\(descriptor.fileName ?? "")")
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                        .textSelection(.enabled)
                }
                if descriptor.engine == .llamaCpp {
                    Text("Context: \(descriptor.runtimeContextTokens) tokens (runtime limit)")
                        .font(.caption2)
                        .foregroundStyle(.tertiary)
                }
            }
        }
        .padding(.vertical, 2)
    }

    private var isDownloading: Bool { manager.isDownloading(descriptor) }

    @ViewBuilder
    private var actionControl: some View {
        if descriptor.engine == .appleFoundationModels {
            Text("Built-in")
                .font(.caption)
                .foregroundStyle(.secondary)
        } else if isDownloading {
            Button("Cancel") {
                manager.cancelDownload(descriptor)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
        } else if manager.isInstalled(descriptor) {
            HStack(spacing: 6) {
                if manager.isLoaded(descriptor) {
                    Button("Unload") {
                        manager.unloadFromMemory()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
                Image(systemName: "checkmark.circle.fill")
                    .foregroundStyle(.green)
                    .font(.caption)
                Button("Delete", role: .destructive) {
                    manager.delete(descriptor)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
        } else {
            Button("Download") {
                manager.download(descriptor)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.small)
        }
    }
}
