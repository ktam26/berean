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
