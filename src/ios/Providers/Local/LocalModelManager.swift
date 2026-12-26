import Foundation
import Combine
import CryptoKit
#if canImport(UIKit)
import UIKit
#endif

/// Download manager for on-device GGUF models.
///
/// Files are stored under `Application Support/LocalModels/<id>.gguf`. The
/// manager downloads straight from `huggingface.co/<repo>/resolve/main/<file>`,
/// reports progress and errors per model, and lets the user delete a model to
/// free space. No cloud API and no API key are involved.
final class LocalModelManager: NSObject, ObservableObject, URLSessionDownloadDelegate {
    static let shared = LocalModelManager()

    /// Progress in 0...1 for models currently downloading.
    @Published private(set) var progress: [String: Double] = [:]
    /// Ids whose file is present on disk.
    @Published private(set) var installedIDs: Set<String> = []
    /// Last error message per model id.
    @Published private(set) var errors: [String: String] = [:]
    /// Id of the GGUF model currently loaded in memory, if any.
    @Published private(set) var loadedModelID: String? = nil

    private var tasks: [Int: String] = [:]          // taskIdentifier -> model id
    private var idByTask: [String: URLSessionDownloadTask] = [:]
    private var session: URLSession!
    private let fileManager = FileManager.default
    private var memoryWarningObserver: NSObjectProtocol?

    private override init() {
        super.init()
        let config = URLSessionConfiguration.default
        config.requestCachePolicy = .reloadIgnoringLocalCacheData
        config.timeoutIntervalForRequest = 60
        config.timeoutIntervalForResource = 3600
        let queue = OperationQueue.main
        queue.maxConcurrentOperationCount = 1
        session = URLSession(configuration: config, delegate: self, delegateQueue: queue)
        refreshInstalled()
        // A memory warning is the system asking for room. Unload the model;
        // a running answer stops first and frees its memory when it ends.
        #if canImport(UIKit)
        memoryWarningObserver = NotificationCenter.default.addObserver(
            forName: UIApplication.didReceiveMemoryWarningNotification, object: nil, queue: .main
        ) { [weak self] _ in
            self?.unloadFromMemory()
        }
        #endif
    }

    deinit {
        if let memoryWarningObserver {
            NotificationCenter.default.removeObserver(memoryWarningObserver)
        }
    }

    // MARK: - Paths

    var modelsDirectory: URL {
        let base = fileManager.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSTemporaryDirectory())
        return base.appendingPathComponent("LocalModels", isDirectory: true)
    }

    func fileURL(for descriptor: LocalModelDescriptor) -> URL {
        modelsDirectory.appendingPathComponent("\(descriptor.id).gguf")
    }

    func isInstalled(_ descriptor: LocalModelDescriptor) -> Bool {
        descriptor.engine == .appleFoundationModels || installedIDs.contains(descriptor.id)
    }

    func installedURL(for descriptor: LocalModelDescriptor) -> URL? {
        guard descriptor.engine == .llamaCpp, installedIDs.contains(descriptor.id) else { return nil }
        let url = fileURL(for: descriptor)
        return fileManager.fileExists(atPath: url.path) ? url : nil
    }

    // MARK: - Checksum

    /// SHA-256 of a file, read in chunks so multi-GB models stay out of memory.
    static func sha256Hex(of url: URL) throws -> String {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        var hasher = SHA256()
        while true {
            let chunk = try handle.read(upToCount: 1024 * 1024) ?? Data()
            if chunk.isEmpty { break }
            hasher.update(data: chunk)
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }

    /// Return the installed file only after its SHA-256 matches the descriptor.
    /// A mismatch deletes the file and throws with both hashes.
    func verifiedInstalledURL(for descriptor: LocalModelDescriptor) throws -> URL {
        guard let expected = descriptor.sha256, !expected.isEmpty else {
            throw LocalProviderError.modelChecksumMismatch(
                descriptor.displayName, "(no pinned SHA-256)", "(not computed)"
            )
        }
        guard let url = installedURL(for: descriptor) else {
            throw LocalProviderError.modelNotDownloaded(descriptor.displayName)
        }
        let actual: String
        do {
            actual = try Self.sha256Hex(of: url)
        } catch {
            throw LocalProviderError.modelChecksumMismatch(
                descriptor.displayName, expected, "unreadable: \(error.localizedDescription)"
            )
        }
        guard actual.lowercased() == expected.lowercased() else {
            try? fileManager.removeItem(at: url)
            DispatchQueue.main.async { self.refreshInstalled() }
            throw LocalProviderError.modelChecksumMismatch(descriptor.displayName, expected, actual)
        }
        return url
    }

    func isDownloading(_ descriptor: LocalModelDescriptor) -> Bool {
        progress[descriptor.id] != nil
    }

    func refreshInstalled() {
        var found = Set<String>()
        for d in LocalModelCatalog.ggufModels where fileManager.fileExists(atPath: fileURL(for: d).path) {
            found.insert(d.id)
        }
        installedIDs = found
    }

    // MARK: - Actions

    func download(_ descriptor: LocalModelDescriptor) {
        guard descriptor.engine == .llamaCpp, let url = descriptor.downloadURL else { return }
        guard !isDownloading(descriptor), !installedIDs.contains(descriptor.id) else { return }

        errors[descriptor.id] = nil
        progress[descriptor.id] = 0
        let task = session.downloadTask(with: url)
        idByTask[descriptor.id] = task
        tasks[task.taskIdentifier] = descriptor.id
        task.resume()
    }

    func cancelDownload(_ descriptor: LocalModelDescriptor) {
        guard let task = idByTask[descriptor.id] else { return }
        task.cancel()
        idByTask[descriptor.id] = nil
        tasks[task.taskIdentifier] = nil
        progress[descriptor.id] = nil
    }

    func delete(_ descriptor: LocalModelDescriptor) {
        guard descriptor.engine == .llamaCpp else { return }
        cancelDownload(descriptor)
        // Free the weights before the file disappears.
        LocalEngineCache.shared.unload(modelID: descriptor.id)
        refreshLoadedState()
        let url = fileURL(for: descriptor)
        try? fileManager.removeItem(at: url)
        installedIDs.remove(descriptor.id)
        errors[descriptor.id] = nil
    }

    // MARK: - Loaded model (memory)

    /// True when this model is the one loaded in memory.
    func isLoaded(_ descriptor: LocalModelDescriptor) -> Bool {
        loadedModelID == descriptor.id
    }

    /// Read the engine cache and publish the loaded model id.
    func refreshLoadedState() {
        let current = LocalEngineCache.shared.loadedModelID
        if loadedModelID != current { loadedModelID = current }
    }

    /// Stop any answer and free the loaded model's memory.
    func unloadFromMemory() {
        LocalEngineCache.shared.unloadAll()
        loadedModelID = nil
    }

    // MARK: - URLSessionDownloadDelegate

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
                    totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        guard let id = tasks[downloadTask.taskIdentifier] else { return }
        if totalBytesExpectedToWrite > 0 {
            progress[id] = min(1, Double(totalBytesWritten) / Double(totalBytesExpectedToWrite))
        } else if let size = LocalModelCatalog.descriptor(for: id)?.sizeBytes, size > 0 {
            progress[id] = min(1, Double(totalBytesWritten) / Double(size))
        }
    }

    func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        guard let taskId = tasks[downloadTask.taskIdentifier],
              let descriptor = LocalModelCatalog.descriptor(for: taskId) else { return }
        defer {
            tasks[downloadTask.taskIdentifier] = nil
            idByTask[taskId] = nil
            progress[taskId] = nil
        }

        // A 4xx/5xx from Hugging Face still "finishes" with an HTML error body.
        if let response = downloadTask.response as? HTTPURLResponse, !(200...299).contains(response.statusCode) {
            errors[taskId] = "Download failed (HTTP \(response.statusCode))."
            return
        }

        guard let expected = descriptor.sha256, !expected.isEmpty else {
            try? fileManager.removeItem(at: location)
            errors[taskId] = "This model has no pinned SHA-256; refusing to install it."
            return
        }
        do {
            let actual = try Self.sha256Hex(of: location)
            guard actual.lowercased() == expected.lowercased() else {
                try? fileManager.removeItem(at: location)
                errors[taskId] = LocalProviderError.modelChecksumMismatch(
                    descriptor.displayName, expected, actual
                ).localizedDescription
                return
            }
            try fileManager.createDirectory(at: modelsDirectory, withIntermediateDirectories: true)
            let destination = fileURL(for: descriptor)
            if fileManager.fileExists(atPath: destination.path) {
                try fileManager.removeItem(at: destination)
            }
            try fileManager.moveItem(at: location, to: destination)
            installedIDs.insert(taskId)
            errors[taskId] = nil
        } catch {
            errors[taskId] = "Could not save model: \(error.localizedDescription)"
        }
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let id = tasks[task.taskIdentifier] else { return }
        if let error, (error as NSError).code != NSURLErrorCancelled {
            errors[id] = error.localizedDescription
        }
        tasks[task.taskIdentifier] = nil
        idByTask[id] = nil
        progress[id] = nil
    }
}
