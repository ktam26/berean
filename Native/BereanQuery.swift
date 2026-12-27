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
    var exactLemma = false
    var sourceNumbering = false

    /// Match OSHB's slash-delimited prefixes and augmented Strong's letters.
    static func strongID(_ raw: String) -> String? {
        let pattern = #"^(?:[bcdiklms]/)*[Hh]?0*([1-9][0-9]{0,3})\s*([a-zA-Z]?)\+?$"#
        guard raw.range(of: pattern, options: .regularExpression) != nil else { return nil }
        return raw.replacingOccurrences(of: pattern, with: "$1$2", options: .regularExpression).lowercased()
    }

    struct Hit: Identifiable, Sendable {
        let id: Int
        let book: String
        let chapter, verse: Int
        let readingChapter, readingVerse: Int
        var readingReference: String { "\(book) \(readingChapter):\(readingVerse)" }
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
        let psalmScope = book == "Psalms" && !sourceNumbering && chapter != nil && chapter != 151
        if let chapter { add(psalmScope ? "coalesce(p.readingChapter,t.chapter) = ?" : "t.chapter = ?", chapter) }
        if let verse { add(psalmScope ? "coalesce(p.readingVerse,t.verse) = ?" : "t.verse = ?", verse) }
        let word = term.precomposedStringWithCanonicalMapping.trimmingCharacters(in: .whitespacesAndNewlines)
        if !word.isEmpty {
            if field == .lemma, !exactLemma, source.isEmpty || source == "oshb",
               let key = Self.strongID(word) {
                clauses.append("t.source = 'oshb'")
                add("t.lemma IN (SELECT lemma FROM mac_hebrew WHERE strong = ?)", key)
            } else {
                add(field == .gloss ? "instr(lower(t.gloss), lower(?)) > 0" : "t.\(field.column) = ?", word)
            }
        }
        let code = morphology.trimmingCharacters(in: .whitespacesAndNewlines)
        if !code.isEmpty { add("instr(t.morph, ?) = 1", code) }
        let condition = clauses.isEmpty ? "" : "WHERE " + clauses.joined(separator: " AND ")
        let reading = """
            LEFT JOIN mac_psalms p ON t.source='lxx' AND t.book='Psalms'
                AND p.chapter=t.chapter AND p.verse=t.verse
            """
        let total = db.scalarInt("SELECT COUNT(*) FROM tokens t " + (psalmScope ? reading + " " : "") + condition, args)
        let ordering = psalmScope ? "readingChapter, readingVerse" : "t.chapter, t.verse"
        let rows = db.rows("""
            SELECT t.*, s.title, s.edition, s.license, s.url AS home, c.rid, c.citation,
                coalesce(m.expansion,'') AS expansion, coalesce(p.readingChapter,t.chapter) AS readingChapter,
                coalesce(p.readingVerse,t.verse) AS readingVerse
            FROM tokens t JOIN sources s ON s.id = t.source
            JOIN mac_citations c ON c.rid = t.rowid
            LEFT JOIN mac_grammar m ON t.source=m.source AND t.morph=m.morph
            \(reading)
            \(condition)
            ORDER BY t.book, \(ordering), t.source, t.position
            LIMIT ? OFFSET ?
            """, args + [limit, page * limit])
        if let error = db.lastError { throw DBError.step(error) }
        let hits = rows.map { row -> Hit in
            func value(_ key: String) -> String { row[key].map { String(describing: $0) } ?? "" }
            return Hit(id: row["rid"] as? Int ?? 0, book: value("book"), chapter: row["chapter"] as? Int ?? 0,
                       verse: row["verse"] as? Int ?? 0, readingChapter: row["readingChapter"] as? Int ?? 0,
                       readingVerse: row["readingVerse"] as? Int ?? 0,
                       recordID: value("citation"), expansion: value("expansion"),
                       reference: "\(value("book")) \(value("chapter")):\(value("verse"))",
                       position: "\(value("source")) · word \(value("position"))", surface: value("surface"), lemma: value("lemma"), morph: value("morph"),
                       gloss: value("gloss"), source: value("source"),
                       credit: ["title", "edition", "license"].map(value).filter { !$0.isEmpty }.joined(separator: " · "),
                       url: value("url").isEmpty ? value("home") : value("url"))
        }
        return Results(hits: hits, total: total, more: (page + 1) * limit < total, sources: sources)
    }
}
