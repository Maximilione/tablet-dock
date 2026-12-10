// Helper Swift per iPad Deck: legge il Calendario di macOS via EventKit.
//
// Due modalità, SEPARATE apposta:
//   status  -> legge solo authorizationStatus(for:.event). Non chiede mai il permesso.
//   fetch   -> chiede il permesso se serve (fa scattare il dialog di sistema) e legge gli eventi.
//
// server.py deve chiamare SOLO "status" finché l'utente non ha dato l'ok esplicito
// al permesso Calendari. "fetch" è l'unica modalità che può far comparire il dialog.
//
// Uso: calendar-helper status
//      calendar-helper fetch

import CoreGraphics
import EventKit
import Foundation

func statusString(_ s: EKAuthorizationStatus) -> String {
    switch s {
    case .notDetermined: return "notDetermined"
    case .restricted: return "restricted"
    case .denied: return "denied"
    case .fullAccess: return "fullAccess"
    case .writeOnly: return "writeOnly"
    @unknown default: return "unknown"
    }
}

func isAuthorized(_ s: EKAuthorizationStatus) -> Bool {
    return s == .fullAccess
}

func printJSON(_ obj: Any) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj) else {
        FileHandle.standardError.write("{\"error\":\"json\"}\n".data(using: .utf8)!)
        exit(1)
    }
    FileHandle.standardOutput.write(data)
    FileHandle.standardOutput.write("\n".data(using: .utf8)!)
}

// Chiede l'accesso SOLO se non ancora determinato/autorizzato. Questa è l'unica
// funzione del programma che può far comparire il dialog di sistema.
func authorizeIfNeeded(_ store: EKEventStore) -> Bool {
    let current = EKEventStore.authorizationStatus(for: .event)
    if isAuthorized(current) { return true }
    let sem = DispatchSemaphore(value: 0)
    var granted = false
    store.requestFullAccessToEvents { ok, _ in
        granted = ok
        sem.signal()
    }
    sem.wait()
    return granted
}

func isoString(_ date: Date) -> String {
    let f = ISO8601DateFormatter()
    f.timeZone = TimeZone.current
    f.formatOptions = [.withInternetDateTime]
    return f.string(from: date)
}

// Colore del calendario come "#RRGGBB" (sRGB), "" se non disponibile.
func hexColor(_ c: CGColor?) -> String {
    guard let c = c, let srgb = CGColorSpace(name: CGColorSpace.sRGB),
          let conv = c.converted(to: srgb, intent: .defaultIntent, options: nil),
          let comps = conv.components, comps.count >= 3 else { return "" }
    func byte(_ v: CGFloat) -> Int { return max(0, min(255, Int((v * 255).rounded()))) }
    return String(format: "#%02X%02X%02X", byte(comps[0]), byte(comps[1]), byte(comps[2]))
}

func eventJSON(_ e: EKEvent) -> [String: Any] {
    // ponytail: note troncate a 600 caratteri, gli inviti Teams/Zoom sono lunghissimi
    var notes = (e.notes ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
    if notes.count > 600 { notes = String(notes.prefix(600)) + "…" }
    return [
        "title": e.title ?? "",
        "start": isoString(e.startDate),
        "end": isoString(e.endDate),
        "allDay": e.isAllDay,
        "calendar": e.calendar?.title ?? "",
        "color": hexColor(e.calendar?.cgColor),
        "location": (e.location ?? "").trimmingCharacters(in: .whitespacesAndNewlines),
        "notes": notes
    ]
}

func runStatus() {
    let status = EKEventStore.authorizationStatus(for: .event)
    printJSON(["status": statusString(status)])
}

func runFetch() {
    let store = EKEventStore()
    if !authorizeIfNeeded(store) {
        let status = EKEventStore.authorizationStatus(for: .event)
        printJSON(["authorized": false, "status": statusString(status)])
        return
    }

    let calendar = Calendar.current
    let now = Date()
    let startOfDay = calendar.startOfDay(for: now)
    guard let endOfDay = calendar.date(byAdding: .day, value: 1, to: startOfDay),
          let horizon = calendar.date(byAdding: .day, value: 14, to: now) else {
        printJSON(["authorized": true, "error": "date"])
        return
    }

    let calendars = store.calendars(for: .event)

    let todayPredicate = store.predicateForEvents(withStart: startOfDay, end: endOfDay, calendars: calendars)
    let todayEvents = store.events(matching: todayPredicate).sorted { $0.startDate < $1.startDate }

    let nextPredicate = store.predicateForEvents(withStart: now, end: horizon, calendars: calendars)
    let nextEvents = store.events(matching: nextPredicate).sorted { $0.startDate < $1.startDate }
    let next = nextEvents.first { $0.endDate > now }

    var out: [String: Any] = [
        "authorized": true,
        "status": statusString(EKEventStore.authorizationStatus(for: .event)),
        "today": todayEvents.map(eventJSON)
    ]
    if let next = next {
        out["next"] = eventJSON(next)
    } else {
        out["next"] = NSNull()
    }
    printJSON(out)
}

// Intervallo arbitrario di date (per la vista mensile). NON chiede mai il permesso:
// se non già autorizzato, risponde authorized:false (lo status-check fa scattare
// il dialog solo in runFetch, qui no, di proposito).
func runRange(_ startStr: String, _ endStr: String) {
    let status = EKEventStore.authorizationStatus(for: .event)
    guard isAuthorized(status) else {
        printJSON(["authorized": false, "status": statusString(status)])
        return
    }
    let iso = ISO8601DateFormatter()
    iso.formatOptions = [.withInternetDateTime]
    guard let start = iso.date(from: startStr), let end = iso.date(from: endStr) else {
        printJSON(["authorized": true, "status": statusString(status), "error": "date"])
        return
    }
    let store = EKEventStore()
    let calendars = store.calendars(for: .event)
    let predicate = store.predicateForEvents(withStart: start, end: end, calendars: calendars)
    let events = store.events(matching: predicate).sorted { $0.startDate < $1.startDate }
    printJSON(["authorized": true, "status": statusString(status), "events": events.map(eventJSON)])
}

let args = CommandLine.arguments
let mode = args.count > 1 ? args[1] : "status"

switch mode {
case "status":
    runStatus()
case "fetch":
    runFetch()
case "range":
    if args.count > 3 {
        runRange(args[2], args[3])
    } else {
        FileHandle.standardError.write("uso: calendar-helper range <inizioISO> <fineISO>\n".data(using: .utf8)!)
        exit(2)
    }
default:
    FileHandle.standardError.write("uso: calendar-helper status|fetch|range\n".data(using: .utf8)!)
    exit(2)
}
