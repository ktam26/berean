"""Apply the Berean overlay to a fresh, disposable Emmaus checkout."""
from pathlib import Path
import re
import shutil
import sys

here = Path(__file__).resolve().parent
src = Path(sys.argv[1]).resolve() / 'Sources' / 'Emmaus'


def swap(text, before, after):
    if text.count(before) != 1:
        raise ValueError(f'Expected one copy of {before!r} in pinned Emmaus')
    return text.replace(before, after)


def remove(text, start, stop):
    first = text.index(start)
    return text[:first] + text[text.index(stop, first):]


changes = {}
for path in src.rglob('*.swift'):
    name = path.stem
    text = original = path.read_text()
    if name == 'AppState':
        text = swap(text, 'let updater = Updater()', '@Published var showingResearch = false')
        text = remove(text, '        if ProcessInfo.processInfo.environment["EMMAUS_CHECK_UPDATES"]', '\n    }\n')
    if name == 'EmmausApp':
        text = swap(text, 'Button("Check for Updates…") { app.updater.checkForUpdates() }',
                    'Button("Original Languages…") { app.showingResearch = true }\n'
                    '                .keyboardShortcut("l", modifiers: [.command, .shift])')
        text = swap(text, 'RootView()\n', 'RootView()\n'
                    '            .sheet(isPresented: $app.showingResearch) { BereanResearch(app: app) }\n')
    if name == 'RootView':
        text = swap(text, '            jumpButton\n', '''            jumpButton
            Button { app.showingResearch = true } label: {
                HStack {
                    Image(systemName: "text.book.closed")
                    Text("Original languages")
                    Spacer()
                    Text("⌘⇧L").font(.caption)
                }
                .padding(.horizontal, 20).padding(.bottom, 10)
                .foregroundStyle(t.accent)
            }.buttonStyle(.plain)
''')
        text = swap(text, 'Scripture, opened.', 'Read · Examine · Compare')
    if name == 'SettingsView':
        for section, following in [('updateCard', 'dataCard'), ('supportCard', 'aboutCard')]:
            text = swap(text, '                ' + section + '\n', '')
            text = remove(text, '    private var ' + section, '    private var ' + following)
    if name == 'UserStore':
        text = remove(text, '    static func migrateIfNeeded()', '    static func ensureSupportDirectory()')
        text = swap(text, '        migrateIfNeeded()\n', '')
    if name not in ('FollowModels', 'Support', 'PackStore', 'L10nGenerated'):
        text = re.sub(r'\bEmmaus\b', 'Berean', text)
    if name == 'L10nGenerated':
        text = text.replace('table["app_name"] = L10nString(text: "Emmaus")',
                            'table["app_name"] = L10nString(text: "Berean")')
    if name == 'SettingsView':
        text = swap(text, 'Text("Source-available under', 'Text("Based on Emmaus © 2026 Helioryn. Source-available under')
    text = text.replace('"EMMAUS_', '"BEREAN_')
    if text != original:
        changes[path] = text

for name in ['AppState', 'EmmausApp', 'RootView', 'UserStore', 'SettingsView']:
    if src / (name + '.swift') not in changes:
        raise SystemExit(f'Missing upstream source {name}')
(src / 'Updater.swift').unlink()
for path, text in changes.items():
    path.write_text(text)
for path in here.glob('Berean*.swift'):
    shutil.copyfile(path, src / path.name)
