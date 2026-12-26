import Foundation

/// One concordance query. Each call gets its own read-only connection on a worker thread.
struct BereanQuery: Sendable {
    enum Field: String, CaseIterable, Sendable {
        case lemma = "Lemma", surface = "Word form", gloss = "Gloss"
        var column: String {
            switch self {
            case .lemma: return "lemma"
            case .surface: return "surface"
            case .gloss: return "gloss"
            }
        }
    }
    static let pageSize = 80
    var field: Field = .lemma
    var term = ""
    var morphology = ""
    var source = ""
    var book = ""
    var chapter: Int?
    var verse: Int?
    var page = 0
    var allowed: Set<String>? = nil
    var limit = pageSize
    var recordID = ""

    struct Hit: Identifiable, Sendable {
        let id: Int
        let book: String
        let chapter, verse: Int
        let recordID, expansion: String
        let reference, position, surface, lemma, morph, gloss, source, credit, url: String
        var citation: String {
            [reference, position, surface, lemma, morph, gloss, credit, url, recordID]
                .filter { !$0.isEmpty }.joined(separator: " · ")
        }
    }

    static func safeLink(_ address: String) -> URL? {
        guard let url = URL(string: address), url.scheme == "https",
              let host = url.host, ["github.com", "biblehub.com"].contains(host) else { return nil }
        return url
    }

    struct Results: Sendable {
        let hits: [Hit]
        let total: Int
        let more: Bool
        let sources: [String: String]
    }

    func run(path: String) throws -> Results {
        let db = try Database(path: path, readonly: true)
        let catalogs = db.rows("SELECT id, title, edition FROM sources")
        if let error = db.lastError { throw DBError.step(error) }
        var sources = [String: String]()
        for row in catalogs {
            if let key = row["id"] as? String, allowed?.contains(key) != false {
                sources[key] = [row["title"], row["edition"]].compactMap { $0 as? String }.joined(separator: " · ")
            }
        }
        var clauses = [String]()
        var args = [Any?]()
        func add(_ sql: String, _ value: Any) {
            clauses.append(sql)
            args.append(value)
        }
        if let allowed {
            guard !allowed.isEmpty else { return Results(hits: [], total: 0, more: false, sources: [:]) }
            clauses.append("t.source IN (" + Array(repeating: "?", count: allowed.count).joined(separator: ",") + ")")
            args.append(contentsOf: allowed.sorted())
        }
        if !recordID.isEmpty { add("t.rowid = (SELECT rid FROM mac_citations WHERE citation = ?)", recordID) }
        if !source.isEmpty { add("t.source = ?", source) }
        if !book.isEmpty { add("t.book = ?", book) }
        if let chapter { add("t.chapter = ?", chapter) }
        if let verse { add("t.verse = ?", verse) }
        let word = term.precomposedStringWithCanonicalMapping.trimmingCharacters(in: .whitespacesAndNewlines)
        if !word.isEmpty {
            add(field == .gloss ? "instr(lower(t.gloss), lower(?)) > 0" : "t.\(field.column) = ?", word)
        }
        let code = morphology.trimmingCharacters(in: .whitespacesAndNewlines)
        if !code.isEmpty { add("instr(t.morph, ?) = 1", code) }
        let condition = clauses.isEmpty ? "" : "WHERE " + clauses.joined(separator: " AND ")
        let total = db.scalarInt("SELECT COUNT(*) FROM tokens t " + condition, args)
        let rows = db.rows("""
            SELECT t.*, s.title, s.edition, s.license, s.url AS home, c.rid, c.citation,
                coalesce(m.expansion,'') AS expansion
            FROM tokens t JOIN sources s ON s.id = t.source
            JOIN mac_citations c ON c.rid = t.rowid
            LEFT JOIN morphology m ON t.source = 'morphgnt' AND t.morph = m.morph
            \(condition)
            ORDER BY t.book, t.chapter, t.verse, t.source, t.position
            LIMIT ? OFFSET ?
            """, args + [limit, page * limit])
        if let error = db.lastError { throw DBError.step(error) }
        let hits = rows.map { row -> Hit in
            func value(_ key: String) -> String { row[key].map { String(describing: $0) } ?? "" }
            return Hit(id: row["rid"] as? Int ?? 0, book: value("book"), chapter: row["chapter"] as? Int ?? 0,
                       verse: row["verse"] as? Int ?? 0, recordID: value("citation"), expansion: value("expansion"),
                       reference: "\(value("book")) \(value("chapter")):\(value("verse"))",
                       position: "\(value("source")) · word \(value("position"))", surface: value("surface"), lemma: value("lemma"), morph: value("morph"),
                       gloss: value("gloss"), source: value("source"),
                       credit: ["title", "edition", "license"].map(value).filter { !$0.isEmpty }.joined(separator: " · "),
                       url: value("url").isEmpty ? value("home") : value("url"))
        }
        return Results(hits: hits, total: total, more: (page + 1) * limit < total, sources: sources)
    }
}
