import AppKit
import SwiftUI

typealias Word = BereanQuery.Hit

@main enum Launch {
    @MainActor static func main() throws {
        guard CommandLine.arguments.contains("--check-library") else {
            StudyApp.main()
            return
        }
        let app = AppState(test: true)
        guard let word = app.current, word.lemma == "ἁρπαγμός", word.verse == 6 else {
            throw DBError.step("Philippians 2:6 unavailable. " + app.error)
        }
        print("Selected", word.citation)
        if app.hasLexicon {
            precondition(app.dictionary.count == 2)
            print("Abbott-Smith records:", app.dictionary.count)
        }
        app.resolve(word.recordID)
        precondition(app.current?.id == word.id)
        app.open(reference: "Judges 6:14")
        precondition(Set(app.words.filter { $0.verse == 14 }.map(\.source)) == ["oshb","lxx","swete"])
        if app.allowed.contains("bdb"), let hebrew = app.words.first(where: { $0.source == "oshb" && $0.verse == 14 && $0.lemma.contains("3068") }) {
            app.select(hebrew)
            precondition(!app.dictionary.isEmpty)
            print("BDB outline records:", app.dictionary.count)
        }
        app.open(reference: "Luke 2:49")
        precondition(app.words.contains { $0.verse == 49 && $0.surface == "πατρός" })
        if app.catalog["Psalms"]?["lxx"] != nil {
            app.open(reference: "Psalms 10:1")
            guard let greek = app.byVerse[1]?["lxx"]?.first else { throw DBError.step("Missing LXX Psalm 9:22") }
            precondition(greek.reference == "Psalms 9:22")
            app.resolve(greek.recordID)
            precondition(app.chapter == 10 && app.selectedVerse == 1 && app.current?.id == greek.id)
        }
        print("Offline navigation and record lookup passed across", app.books.count, "books")
    }
}

struct StudyApp: App {
    @StateObject var app = AppState()
    var body: some Scene {
        Window("Berean", id: "reader") {
            Desk(app: app).frame(minWidth: 900, minHeight: 630).preferredColorScheme(.light)
        }
        .defaultSize(width: 1100, height: 760)
        .commands {
            CommandMenu("Study") {
                Button("Original Languages…") { app.search() }.keyboardShortcut("l", modifiers: [.command,.shift])
                Button("Previous Word") { app.move(-1) }.keyboardShortcut("[", modifiers: [.command])
                Button("Next Word") { app.move(1) }.keyboardShortcut("]", modifiers: [.command])
            }
        }
    }
}

@MainActor final class AppState: ObservableObject {
    struct Book { var name: String }
    let theme = AppTheme.parchment.theme
    let path = Bundle.main.path(forResource: "research", ofType: "sqlite") ?? ""
    var db: Database?
    @Published var book = "Philippians"
    @Published var chapter = 2
    @Published var words: [Word] = []
    @Published var current: Word?
    @Published var error = ""
    @Published var notice = ""
    @Published var searching = false
    @Published var allowed: Set<String> = []
    var initial: BereanQuery?
    var activeBook: Book? { Book(name: book) }
    var chapterTitle: String { "\(book) \(chapter)" }
    var selectedVerse: Int? { current?.readingVerse }
    var sources = [String:String]()
    var catalog = [String:[String:[Int]]]()
    var books: [String] { catalog.keys.filter { !chapters($0).isEmpty }.sorted() }
    var verses: [Int] = []
    var byVerse = [Int:[String:[Word]]]()
    var hasLexicon = false
    var dictionary = [[String:Any]]()

    init(test: Bool = false) {
        do {
            let library = try Database(path: path, readonly: true)
            db = library
            for row in library.rows("SELECT id,title FROM sources WHERE id IN (SELECT DISTINCT source FROM tokens)") {
                if let key = row["id"] as? String { sources[key] = row["title"] as? String }
            }
            hasLexicon = library.scalarInt("SELECT count(*) FROM sqlite_master WHERE type='table' AND name='lexicon'") == 1
            if hasLexicon {
                sources["abbott-smith"] = "Abbott-Smith · Greek lexicon"
                if library.scalarInt("SELECT EXISTS (SELECT 1 FROM lexicon WHERE source='bdb')") == 1 {
                    sources["bdb"] = "Brown–Driver–Briggs · Hebrew outline"
                }
            }
            let saved = test ? nil : UserDefaults.standard.stringArray(forKey: "editions")
            allowed = Set(saved ?? Array(sources.keys)).intersection(sources.keys)
            for row in library.rows("SELECT DISTINCT book, source, chapter FROM tokens ORDER BY chapter") {
                if let b = row["book"] as? String, let s = row["source"] as? String, let n = row["chapter"] as? Int {
                    catalog[b,default: [:]][s,default: []].append(n)
                }
            }
            load(book, chapter, 6, lemma: "ἁρπαγμός")
        } catch { self.error = error.localizedDescription }
    }

    func chapters(_ title: String) -> [Int] {
        Array(Set((catalog[title] ?? [:]).filter { allowed.contains($0.key) }.values.flatMap { $0 })).sorted()
    }

    func toggle(_ key: String) {
        if allowed.contains(key) { allowed.remove(key) } else { allowed.insert(key) }
        UserDefaults.standard.set(Array(allowed), forKey: "editions")
        load(book, chapter, selectedVerse)
    }

    func load(_ title: String, _ number: Int, _ verse: Int? = nil, lemma: String? = nil, id: Int? = nil) {
        error = ""
        notice = ""
        words = []
        byVerse = [:]
        verses = []
        current = nil
        dictionary = []
        guard let valid = books.first else { error = "Choose a text in Sources to start reading."; return }
        book = books.contains(title) ? title : valid
        let available = chapters(book)
        chapter = available.contains(number) ? number : available[0]
        do {
            let request = BereanQuery(book: book, chapter: chapter, allowed: allowed, limit: -1)
            words = try request.run(path: path).hits
            byVerse = Dictionary(grouping: words, by: \.readingVerse).mapValues { Dictionary(grouping: $0, by: \.source) }
            verses = byVerse.keys.sorted()
            if let word = words.first(where: { id != nil ? $0.id == id : ($0.readingVerse == verse && (lemma == nil || $0.lemma == lemma)) }) ?? words.first {
                select(word)
            }
        } catch { self.error = error.localizedDescription }
    }

    func select(_ word: Word) {
        notice = ""
        current = word
        dictionary = []
        let lexicon = word.source == "oshb" ? "bdb" : "abbott-smith"
        if allowed.contains(lexicon) && !word.lemma.isEmpty {
            var key = word.lemma.precomposedStringWithCanonicalMapping
            if lexicon == "bdb" {
                key = BereanQuery.strongID(key) ?? String(key.split(separator: "/").last ?? "")
            }
            dictionary = db?.rows("SELECT text,url,citation,edition,license,attribution FROM lexicon WHERE source=? AND lemma=? ORDER BY rowid", [lexicon, key]) ?? []
        }
    }

    func move(_ amount: Int) {
        guard let index = words.firstIndex(where: { $0.id == current?.id }), words.indices.contains(index + amount) else { return }
        select(words[index + amount])
    }

    func open(reference: String) {
        guard let space = reference.lastIndex(of: " ") else { return }
        let numbers = reference[reference.index(after: space)...].split(separator: ":")
        guard numbers.count == 2, let c = Int(numbers[0]), let v = Int(numbers[1]) else { return }
        load(String(reference[..<space]), c, v)
    }

    func resolve(_ id: String) {
        let query = BereanQuery(allowed: allowed, recordID: id)
        guard !id.isEmpty, let word = try? query.run(path: path).hits.first else {
            notice = "Unverified. Check the record ID and enabled editions."
            return
        }
        load(word.book, word.readingChapter, word.readingVerse, id: word.id)
        notice = "Record matches this edition."
    }

    func search(_ word: Word? = nil) {
        initial = word.map { BereanQuery(term: $0.lemma, source: $0.source) }
        searching = true
    }
}

struct Desk: View {
    @ObservedObject var app: AppState
    @AppStorage("readingSize") var size = 22.0
    @AppStorage("glossFirst") var glossFirst = false
    @State private var lookup = ""
    var t: Theme { app.theme }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Label("Berean", systemImage: "book.pages").font(.system(size: 23, weight: .semibold, design: .serif))
                Divider().frame(height: 25)
                Picker("Book", selection: Binding(get: { app.book }, set: { app.load($0, 1) })) {
                    ForEach(app.books, id: \.self) { Text($0) }
                }.labelsHidden().frame(width: 145)
                Picker("Chapter", selection: Binding(get: { app.chapter }, set: { app.load(app.book, $0) })) {
                    ForEach(app.chapters(app.book), id: \.self) { Text("Ch. \($0)") }
                }.labelsHidden().frame(width: 85)
                Picker("Verse", selection: Binding(get: { app.selectedVerse ?? 0 }, set: { v in
                    if let word = app.words.first(where: { $0.readingVerse == v }) { app.select(word) }
                })) {
                    ForEach(app.verses, id: \.self) { Text("v. \($0)") }
                }.labelsHidden().frame(width: 77)
                Spacer()
                Stepper("Text size", value: $size, in: 16...36, step: 2).labelsHidden().help("Text size")
                Menu("Sources") {
                    ForEach(app.sources.keys.sorted(), id: \.self) { key in
                        Toggle(app.sources[key] ?? key, isOn: Binding(get: { app.allowed.contains(key) }, set: { _ in app.toggle(key) }))
                            .disabled(app.allowed.contains(key) && !["abbott-smith","bdb"].contains(key) && app.allowed.subtracting(["abbott-smith","bdb"]).count == 1)
                    }
                    Divider()
                    ForEach(["Research", "LEXICON", "Berean", "DATA-LICENSES"], id: \.self) { name in
                        if let url = Bundle.main.url(forResource: name, withExtension: "md") {
                            Button(name + " · credits and notes") { NSWorkspace.shared.open(url) }
                        }
                    }
                }.fixedSize()
                Button { app.search() } label: { Label("Search", systemImage: "magnifyingglass") }
                    .keyboardShortcut("f").buttonStyle(.borderedProminent)
            }.padding(.horizontal, 22).padding(.vertical, 15)
            Divider()
            if app.error.isEmpty {
                HStack(spacing: 0) {
                    chapterView
                    Divider()
                    ScrollView {
                        VStack(alignment: .leading, spacing: 15) {
                            if let word = app.current { inspector(word) }
                        }.padding(23).frame(maxWidth: .infinity, alignment: .leading)
                    }.frame(width: 352).background(t.panel)
                }
            } else {
                ContentUnavailableView("Library unavailable", systemImage: "books.vertical", description: Text(app.error))
            }
        }
        .foregroundStyle(t.ink).background(t.bg).tint(t.accent)
        .sheet(isPresented: $app.searching) { BereanResearch(app: app, allowed: app.allowed, initial: app.initial) { hit in
            app.load(hit.book, hit.readingChapter, hit.readingVerse, id: hit.id)
        } }
    }

    var chapterView: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 10) {
                    Text(app.chapterTitle).font(.system(size: 31, weight: .semibold, design: .serif))
                    if app.book == "Psalms" {
                        Text(app.chapter == 151 ? "Psalm 151 uses LXX numbering." :
                            "Navigation uses Hebrew numbering. Each edition shows its own reference. Verse and word alignment is unverified.")
                            .font(.callout).foregroundStyle(t.secondary)
                    } else if app.words.contains(where: { $0.source == "lxx" }) && app.words.contains(where: { $0.source == "oshb" }) {
                        Text("The same verse number can identify different material across editions.")
                            .font(.callout).foregroundStyle(t.secondary)
                    }
                    Text("Select a word to inspect its source.").foregroundStyle(t.secondary).padding(.bottom, 10)
                    ForEach(app.verses, id: \.self) { v in
                        HStack(alignment: .top, spacing: 12) {
                            Button(String(v)) {
                                if let word = app.words.first(where: { $0.readingVerse == v }) { app.select(word) }
                            }.font(.caption.bold()).foregroundStyle(t.accent).buttonStyle(.plain).frame(width: 27, alignment: .trailing)
                            VStack(alignment: .leading, spacing: 10) {
                                ForEach(["oshb","lxx","swete","morphgnt"], id: \.self) { source in
                                    if let words = app.byVerse[v]?[source] {
                                        if source != "morphgnt" || v == app.verses.first {
                                            Text((app.sources[source] ?? source) + (app.book == "Psalms" ? " · " + (words.first?.reference ?? "") : ""))
                                                .font(.caption.bold()).foregroundStyle(t.secondary)
                                        }
                                        Text(line(words)).font(.system(size: size, design: .serif))
                                            .lineSpacing(6).tint(t.ink)
                                            .environment(\.layoutDirection, source == "oshb" ? .rightToLeft : .leftToRight)
                                            .frame(maxWidth: .infinity, alignment: source == "oshb" ? .trailing : .leading)
                                            .environment(\.openURL, OpenURLAction { url in
                                                if let n = Int(url.lastPathComponent), let word = words.first(where: { $0.id == n }) {
                                                    app.select(word)
                                                }
                                                return .handled
                                            })
                                    }
                                }
                            }
                        }
                        .padding(11).background(v == app.selectedVerse ? t.card : .clear, in: RoundedRectangle(cornerRadius: 9))
                        .id(v)
                    }
                }.padding(24)
            }
            .onChange(of: app.current?.reference, initial: true) { _, _ in
                if let v = app.selectedVerse { proxy.scrollTo(v, anchor: UnitPoint(x: 0, y: 0.28)) }
            }
        }
    }

    func line(_ words: [Word]) -> AttributedString {
        var result = AttributedString()
        for word in words {
            var span = AttributedString(word.surface)
            span.link = URL(string: "berean://word/\(word.id)")
            span.underlineStyle = Text.LineStyle(pattern: .solid, color: .clear)
            if word.id == app.current?.id { span.backgroundColor = t.selection }
            if !result.characters.isEmpty { result += AttributedString(" ") }
            result += span
        }
        return result
    }

    @ViewBuilder func inspector(_ word: Word) -> some View {
        HStack {
            Text(word.reference).font(.headline)
            Spacer()
            Button { app.move(-1) } label: { Image(systemName: "chevron.left") }.help("Previous word")
            Button { app.move(1) } label: { Image(systemName: "chevron.right") }.help("Next word")
        }
        Text(word.position).font(.caption).foregroundStyle(t.secondary)
        Text(glossFirst && !word.gloss.isEmpty ? word.gloss : word.surface)
            .font(.system(size: 29, weight: .medium, design: .serif)).textSelection(.enabled)
        if !word.gloss.isEmpty {
            Text(glossFirst ? word.surface : "Study hint · " + word.gloss).font(.title3).textSelection(.enabled)
        }
        Toggle("Show hints first", isOn: $glossFirst).toggleStyle(.switch).controlSize(.small)
        Divider()
        if !word.lemma.isEmpty {
            Text("Lemma   " + word.lemma).font(.title3).textSelection(.enabled)
            Button("Find occurrences in this edition") { app.search(word) }
        }
        Text(word.morph.isEmpty ? "No morphology supplied" : word.morph).font(.body.monospaced()).textSelection(.enabled)
        if !word.expansion.isEmpty { Text(word.expansion).textSelection(.enabled) }
        Divider()
        Text(word.credit).font(.callout).foregroundStyle(t.secondary).textSelection(.enabled)
        Text(word.recordID).font(.caption.monospaced()).textSelection(.enabled)
        HStack {
            Button("Copy ID") { copy(word.recordID) }
            Button("Copy citation") { copy(word.citation) }
            if let url = BereanQuery.safeLink(word.url) { Link("Source ↗", destination: url) }
        }
        HStack {
            TextField("Paste a record ID", text: $lookup).onSubmit { app.resolve(lookup) }
            Button("Check") { app.resolve(lookup) }
        }
        if !app.notice.isEmpty { Text(app.notice).foregroundStyle(t.accent) }
        if app.allowed.contains(word.source == "oshb" ? "bdb" : "abbott-smith") {
            Divider()
            Text(word.source == "oshb" ? "Brown–Driver–Briggs · outline" : "Abbott-Smith").font(.headline)
            if app.dictionary.isEmpty { Text("No matching headword.").foregroundStyle(t.secondary) }
            ForEach(app.dictionary.indices, id: \.self) { index in
                let row = app.dictionary[index]
                Text(row["text"] as? String ?? "").font(.system(size: 15, design: .serif)).textSelection(.enabled)
                Text(row["citation"] as? String ?? "").font(.caption).textSelection(.enabled)
                if let address = row["url"] as? String, let url = BereanQuery.safeLink(address) { Link("Lexicon source ↗", destination: url) }
            }
        }
    }

    func copy(_ name: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(name, forType: .string)
        app.notice = "Copied to clipboard."
    }
}
