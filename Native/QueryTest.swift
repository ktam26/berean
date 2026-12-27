import Foundation
@main struct VerifyBerean {
    static func main() throws {
        let path = CommandLine.arguments[1]
        let passage = try BereanQuery(book: "Philippians", chapter: 2, verse: 6).run(path: path)
        guard let form = passage.hits.first(where: { $0.lemma == "μορφή" }) else { fatalError("Missing μορφή") }
        precondition(form.citation.contains("SBLGNT") && form.citation.contains("https://"))
        let found = try BereanQuery(term: form.lemma, morphology: String(form.morph.prefix(1)), source: form.source).run(path: path)
        precondition(!found.hits.isEmpty && found.hits.allSatisfy { $0.lemma == form.lemma })
        let parallel = try BereanQuery(book: "Judges", chapter: 6, verse: 14).run(path: path)
        precondition(Set(parallel.hits.map(\.source)).isSuperset(of: ["oshb", "lxx", "swete"]))
        precondition(parallel.hits.contains { $0.source == "oshb" && $0.expansion.contains("wayyiqtol") })
        precondition(parallel.hits.contains { $0.source == "lxx" && $0.expansion.contains("aorist") && $0.expansion.contains("confidence") })
        let all = try BereanQuery(term: "H3068", book: "Judges", chapter: 6).run(path: path)
        let bare = try BereanQuery(term: "3068", book: "Judges", chapter: 6, exactLemma: true).run(path: path)
        precondition(all.total > bare.total && all.hits.contains { $0.lemma == "l/3068" })
        precondition(all.hits.allSatisfy { $0.source == "oshb" && BereanQuery.strongID($0.lemma) == "3068" })
        precondition(BereanQuery.strongID("c/b/1254 a") == "1254a" && BereanQuery.strongID("h01254A") == "1254a")
        precondition(BereanQuery.strongID("33+") == "33" && BereanQuery.strongID("G3068") == nil)
        let db = try Database(path: path, readonly: true)
        if db.scalarInt("SELECT COUNT(*) FROM packs WHERE source='lxx' AND scope='full'") == 1 {
            let shepherd = try BereanQuery(source: "lxx", book: "Psalms", chapter: 23, verse: 1).run(path: path)
            guard let greek = shepherd.hits.first(where: { $0.surface == "ποιμαίνει" }) else {
                fatalError("Missing LXX Psalm 22:1")
            }
            precondition(greek.reference == "Psalms 22:1" && greek.readingReference == "Psalms 23:1")
            precondition(greek.recordID.hasPrefix("lxx|Psalms|22|1|"))
            let direct = try BereanQuery(source: "lxx", book: "Psalms", chapter: 22, verse: 1, sourceNumbering: true).run(path: path)
            precondition(direct.hits.map(\.id) == shepherd.hits.map(\.id))
            let split = try BereanQuery(source: "lxx", book: "Psalms", chapter: 116, limit: -1).run(path: path)
            precondition(Set(split.hits.map(\.chapter)) == [114, 115])
            precondition(!split.hits.contains { $0.readingVerse == 14 })
            let merged = try BereanQuery(source: "lxx", book: "Psalms", chapter: 10, verse: 1).run(path: path)
            precondition(merged.hits.first?.reference == "Psalms 9:22")
        }
        let selected = try BereanQuery(recordID: form.recordID).run(path: path)
        let modified = try BereanQuery(recordID: form.recordID + "a").run(path: path)
        let excluded = try BereanQuery(allowed: ["oshb"], recordID: form.recordID).run(path: path)
        precondition(selected.hits.first?.id == form.id && modified.total == 0 && excluded.total == 0)
        let noun = try BereanQuery(term: "ἁρπαγμός", source: "morphgnt").run(path: path)
        precondition(noun.total == 1 && noun.hits.first?.surface == "ἁρπαγμὸν")
        precondition(noun.hits.first?.expansion.contains("accusative") == true)
        let page = try BereanQuery(book: "Luke", chapter: 2, page: 1).run(path: path)
        precondition(page.total > BereanQuery.pageSize && !page.hits.isEmpty)
        let literal = try BereanQuery(field: .gloss, term: "%' OR 1=1 --").run(path: path)
        precondition(literal.hits.isEmpty)
        print("Native passage, source, lemma, morphology and citation checks passed")
    }
}
