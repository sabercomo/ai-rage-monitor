import Darwin
import Foundation

struct RageRuntime {
    let port: Int
    let token: String
    let pid: Int32
    let db: String

    var baseURL: URL {
        URL(string: "http://127.0.0.1:\(port)")!
    }

    func url(path: String, query: [String: String] = [:]) -> URL {
        var components = URLComponents(
            url: baseURL.appendingPathComponent(path),
            resolvingAgainstBaseURL: false
        )!
        var items = [URLQueryItem(name: "token", value: token)]
        for (key, value) in query.sorted(by: { $0.key < $1.key }) {
            items.append(URLQueryItem(name: key, value: value))
        }
        components.queryItems = items
        return components.url!
    }
}

final class RuntimeManager {
    static let shared = RuntimeManager()

    private let fileManager = FileManager.default
    private var starting = false
    private var daemonProcess: Process?
    private(set) var runtime: RageRuntime?

    var supportDirectory: URL {
        fileManager.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/AIRageMonitor", isDirectory: true)
    }

    var dbURL: URL {
        if let path = ProcessInfo.processInfo.environment["RAGE_DB"], !path.isEmpty {
            return URL(fileURLWithPath: path).standardizedFileURL
        }
        if let path = UserDefaults.standard.string(forKey: "rageDBPath"), !path.isEmpty {
            return URL(fileURLWithPath: path).standardizedFileURL
        }
        return supportDirectory.appendingPathComponent("rage.sqlite")
    }

    var runtimeURL: URL { dbURL.deletingLastPathComponent().appendingPathComponent("runtime.json") }

    func loadRuntime() -> RageRuntime? {
        guard
            let data = try? Data(contentsOf: runtimeURL),
            let object = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
            let port = object["port"] as? Int,
            let token = object["token"] as? String,
            let pid = object["pid"] as? Int,
            processAlive(Int32(pid))
        else { return nil }
        return RageRuntime(
            port: port,
            token: token,
            pid: Int32(pid),
            db: object["db"] as? String ?? dbURL.path
        )
    }

    func health(_ runtime: RageRuntime) -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(runtime.port)/health") else { return false }
        var request = URLRequest(url: url)
        request.timeoutInterval = 0.6
        let semaphore = DispatchSemaphore(value: 0)
        var healthy = false
        URLSession.shared.dataTask(with: request) { _, response, _ in
            healthy = (response as? HTTPURLResponse)?.statusCode == 200
            semaphore.signal()
        }.resume()
        _ = semaphore.wait(timeout: .now() + 0.9)
        return healthy
    }

    func ensure(completion: @escaping (RageRuntime?) -> Void) {
        if let runtime = loadRuntime(), health(runtime) {
            self.runtime = runtime
            completion(runtime)
            return
        }
        if starting {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
                self?.ensure(completion: completion)
            }
            return
        }
        starting = true
        startDaemon()
        poll(deadline: Date().addingTimeInterval(12), completion: completion)
    }

    private func poll(deadline: Date, completion: @escaping (RageRuntime?) -> Void) {
        if let runtime = loadRuntime(), health(runtime) {
            self.runtime = runtime
            starting = false
            DispatchQueue.main.async { completion(runtime) }
            return
        }
        if Date() < deadline {
            DispatchQueue.global().asyncAfter(deadline: .now() + 0.4) { [weak self] in
                self?.poll(deadline: deadline, completion: completion)
            }
            return
        }
        starting = false
        DispatchQueue.main.async { completion(nil) }
    }

    private func startDaemon() {
        try? fileManager.createDirectory(
            at: supportDirectory,
            withIntermediateDirectories: true
        )
        let process = Process()
        let bundledRage = Bundle.main.resourceURL.map {
            $0.appendingPathComponent("rage").path
        }
        let candidates = [
            bundledRage,
            fileManager.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/rage").path,
            "/opt/homebrew/bin/rage",
            "/usr/local/bin/rage",
        ].compactMap { $0 }

        if let executable = candidates.first(where: { fileManager.isExecutableFile(atPath: $0) }) {
            process.executableURL = URL(fileURLWithPath: executable)
            process.arguments = ["serve", "--db", dbURL.path]
        } else {
            let sourcePath = UserDefaults.standard.string(forKey: "rageSourcePath")
                ?? fileManager.homeDirectoryForCurrentUser
                    .appendingPathComponent("AI Rage Monitor").path
            let pythonCandidates = [
                "/opt/homebrew/bin/python3",
                "/usr/local/bin/python3",
                "/usr/bin/python3",
            ]
            let python = pythonCandidates.first(where: { fileManager.isExecutableFile(atPath: $0) })
                ?? "/usr/bin/python3"
            process.executableURL = URL(fileURLWithPath: python)
            process.arguments = ["-m", "rage", "serve", "--db", dbURL.path]
            var environment = ProcessInfo.processInfo.environment
            environment["PYTHONPATH"] = sourcePath + "/src"
            process.environment = environment
        }

        let logURL = supportDirectory.appendingPathComponent("daemon.log")
        if !fileManager.fileExists(atPath: logURL.path) {
            fileManager.createFile(atPath: logURL.path, contents: nil)
        }
        if let handle = try? FileHandle(forWritingTo: logURL) {
            handle.seekToEndOfFile()
            process.standardOutput = handle
            process.standardError = handle
        }
        do {
            try process.run()
            daemonProcess = process
        } catch {
            NSLog("AI Rage Monitor: failed to start daemon: \(error)")
        }
    }

    func stopOwnedDaemon() {
        if let process = daemonProcess, process.isRunning {
            process.terminate()
        }
        daemonProcess = nil
    }

    private func processAlive(_ pid: Int32) -> Bool {
        guard pid > 0 else { return false }
        return kill(pid, 0) == 0
    }
}
