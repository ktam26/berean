import AppKit
import SwiftUI

struct BereanResearch: View {
    @ObservedObject var app: AppState
    var allowed: Set<String>? = nil
    var initial: BereanQuery? = nil
    var onSelect: ((BereanQuery.Hit) -> Void)? = nil
    @Environment(\.dismiss) private var dismiss
    @State private var query = BereanQuery()
    @State private var results: BereanQuery.Results?
    @State private var searchID = 0
    @State private var message = ""
    @State private var busy = false

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Original languages").font(.system(size: 25, weight: .semibold, design: .serif))
                Spacer()
                Button("Return to passage") { reset() }
                Button("Done") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            HStack {
                Picker("Field", selection: $query.field) {
                    ForEach(BereanQuery.Field.allCases, id: \.self) { Text($0.rawValue) }
                }.labelsHidden().frame(width: 115)
                TextField(query.field == .gloss ? "Contains…" :
                    (query.field == .lemma ? "Lemma or Hebrew Strong’s number" : "Exact spelling, including accents"), text: $query.term)
                TextField("Morphology prefix", text: $query.morphology).frame(width: 145)
                Button("Search") { search() }.keyboardShortcut(.defaultAction)
            }
            HStack {
                Picker("Scope", selection: scope) {
                    Text(passage).tag(0)
                    Text(app.activeBook?.name ?? "Book").tag(1)
                    Text("All books").tag(2)
                }.frame(maxWidth: 255)
                Picker("Edition", selection: $query.source) {
                    Text("All editions").tag("")
                    ForEach((results?.sources.keys.sorted() ?? []), id: \.self) { id in
                        Text(results?.sources[id] ?? id).tag(id)
                    }
                }
            }
            if query.field == .lemma && (query.source.isEmpty || query.source == "oshb") {
                Toggle("Exact Hebrew lemma", isOn: $query.exactLemma)
                    .help("Match the raw form only. Otherwise H1254 includes prefixes and all lettered entries, and H1254a includes only entry a.")
            }
            if query.book == "Psalms" && query.chapter != nil && query.chapter != 151 {
                Toggle("Use each edition’s own Psalm numbering for this search", isOn: $query.sourceNumbering)
            }
            if query.book == "Psalms" || results?.hits.contains(where: { $0.book == "Psalms" }) == true {
                Text("Results cite original Psalm numbers. Passage navigation uses Hebrew numbering except for LXX 151. Verse alignment is unverified.")
                    .font(.callout).foregroundStyle(.secondary)
            } else {
                Text("Select a lemma to find its occurrences across books in that edition. Select a reference to read it.")
                    .font(.callout).foregroundStyle(.secondary)
            }
            List {
                ForEach(results?.hits ?? []) { hit in
                    resultRow(hit).padding(.vertical, 6)
                }
            }
            .id(searchID)
            .listStyle(.bordered)
            .scrollContentBackground(.hidden)
            .background(app.theme.card)
            .overlay {
                if busy { ProgressView() }
                else if results?.hits.isEmpty != false { Text(message).foregroundStyle(.secondary) }
            }
            HStack {
                if results?.hits.isEmpty == false { Text(message).font(.callout) }
                Spacer()
                Button("Previous") { search(query.page - 1) }.disabled(busy || query.page < 1)
                Button("Next") { search(query.page + 1) }.disabled(busy || results?.more != true)
            }
        }
        .padding(22)
        .frame(width: 820, height: 600)
        .foregroundStyle(app.theme.ink)
        .background(app.theme.bg)
        .tint(app.theme.accent)
        .preferredColorScheme(app.theme.isDark ? .dark : .light)
        .onAppear { if let initial { query = initial; search() } else { reset() } }
        .onSubmit { search() }
        .onChange(of: query.term) { _, _ in query.page = 0 }
    }

    private var passage: String {
        app.chapterTitle + (app.selectedVerse.map { ":\($0)" } ?? "")
    }

    private var scope: Binding<Int> {
        Binding(get: { query.chapter != nil ? 0 : (query.book.isEmpty ? 2 : 1) }, set: { option in
            query.book = option == 2 ? "" : (app.activeBook?.name ?? "")
            query.chapter = option == 0 ? app.chapter : nil
            query.verse = option == 0 ? app.selectedVerse : nil
        })
    }

    private func resultRow(_ hit: BereanQuery.Hit) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 14) {
                Button(hit.book == "Psalms" ? hit.source.uppercased() + " · " + hit.reference : hit.reference) {
                    dismiss()
                    if let onSelect { onSelect(hit) } else { app.open(reference: hit.readingReference) }
                }.buttonStyle(.link)
                Text(hit.surface).font(.title2).textSelection(.enabled)
                if !hit.lemma.isEmpty {
                    Button(hit.lemma) {
                        query = BereanQuery(term: hit.lemma, source: hit.source)
                        search()
                    }.buttonStyle(.link).font(.title3)
                }
                Text(hit.morph).font(.system(.body, design: .monospaced)).textSelection(.enabled)
                Spacer()
                Button("Copy citation") {
                    NSPasteboard.general.clearContents()
                    NSPasteboard.general.setString(hit.citation, forType: .string)
                    message = "Copied citation for \(hit.reference)"
                }
            }
            if !hit.expansion.isEmpty { Text(hit.expansion).textSelection(.enabled) }
            if !hit.gloss.isEmpty { Text("Study hint · " + hit.gloss).textSelection(.enabled) }
            Button("Copy record ID") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(hit.recordID, forType: .string)
                message = "Copied record ID for \(hit.reference)"
            }.buttonStyle(.link)
            HStack {
                Text(hit.position + " · " + hit.credit).foregroundStyle(.secondary)
                if let url = BereanQuery.safeLink(hit.url) { Link("Source ↗", destination: url) }
            }.font(.caption)
        }
    }

    private func reset() {
        query = BereanQuery()
        scope.wrappedValue = 0
        search()
    }

    private func search(_ page: Int = 0) {
        guard let path = Bundle.main.path(forResource: "research", ofType: "sqlite") else {
            message = "The research database is missing from this build."
            return
        }
        query.allowed = allowed
        query.page = page
        searchID += 1
        let request = query, id = searchID
        busy = true
        Task {
            do {
                let output = try await Task.detached(priority: .userInitiated) { try request.run(path: path) }.value
                guard id == searchID else { return }
                results = output
                let start = page * BereanQuery.pageSize
                message = output.hits.isEmpty ? "No matches in the selected installed passages." :
                    "Words \(start + 1)–\(start + output.hits.count) of \(output.total) in selected passages"
            } catch {
                guard id == searchID else { return }
                results = nil
                message = error.localizedDescription
            }
            busy = false
        }
    }
}
