// NSWorkspace posts full wake notifications in the signed-in user's GUI session.
// No automation, screen capture, Accessibility or admin privileges are needed.
import AppKit

func send(_ event: String) {
    FileHandle.standardOutput.write(Data((event + "\n").utf8))
}

if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "raise" {
    // Only consider ordinary windows of Ziggy's dedicated Chrome process.
    guard let pid = Int32(CommandLine.arguments[2]),
          let app = NSRunningApplication(processIdentifier: pid),
          app.bundleIdentifier == "com.google.Chrome",
          let windows = CGWindowListCopyWindowInfo(.optionAll, kCGNullWindowID)
               as? [[String: Any]],
          windows.contains(where: { entry in
              guard entry[kCGWindowOwnerPID as String] as? Int32 == pid,
                    entry[kCGWindowLayer as String] as? Int == 0,
                    let bounds = entry[kCGWindowBounds as String] as? [String: Any],
                    let width = bounds["Width"] as? Double else { return false }
              return width > 100
          }) else { exit(2) }
    app.unhide()
    _ = app.activate(options: [.activateAllWindows])
    exit(0)
}

let center = NSWorkspace.shared.notificationCenter
let wake = center.addObserver(forName: NSWorkspace.didWakeNotification, object: nil,
                              queue: .main) { _ in send("wake") }
let focus = center.addObserver(forName: NSWorkspace.sessionDidBecomeActiveNotification,
                               object: nil, queue: .main) { _ in send("active") }
send("ready")
let parent = getppid()
Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { _ in
    if getppid() != parent || parent <= 1 { exit(0) }
}
RunLoop.main.run()
