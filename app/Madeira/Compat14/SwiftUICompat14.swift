//
//  SwiftUICompat14.swift
//  Madeira
//
//  SwiftUI calls the iPadOS 14.4 build cannot use directly. Each shim calls the
//  real API on every other build, so the iOS 17+ app looks exactly as before;
//  the IDECK_IOS14 build gets the closest iOS 14 equivalent instead.
//

import SwiftUI

extension Color {
    /// `.cyan` arrived in iOS 15; this is the same colour under one name.
    static var ideckCyan: Color {
#if IDECK_IOS14
        Color(red: 0, green: 1, blue: 1)
#else
        .cyan
#endif
    }
    /// `.mint` arrived in iOS 15.
    static var ideckMint: Color {
#if IDECK_IOS14
        Color(red: 0, green: 0.78, blue: 0.75)
#else
        .mint
#endif
    }
    /// `.indigo` arrived in iOS 15.
    static var ideckIndigo: Color {
#if IDECK_IOS14
        Color(red: 0.35, green: 0.34, blue: 0.84)
#else
        .indigo
#endif
    }
    /// `.teal` arrived in iOS 15.
    static var ideckTeal: Color {
#if IDECK_IOS14
        Color(red: 0.19, green: 0.69, blue: 0.78)
#else
        .teal
#endif
    }
}

/// A `Section` with a text title: the `Section(_:content:)` initialiser needs
/// iOS 15, so the 14 build uses the header form instead.
struct IDeckSection<Content: View>: View {
    let title: String
    let content: Content

    init(_ title: String, @ViewBuilder content: () -> Content) {
        self.title = title
        self.content = content()
    }

    var body: some View {
#if IDECK_IOS14
        Section(header: Text(title)) { content }
#else
        Section(title) { content }
#endif
    }
}

extension View {
    /// `overlay(alignment:content:)` (iOS 15): the 14 build places the overlay
    /// as content on top with the older `overlay(_:alignment:)` call.
    func ideckOverlay<Overlay: View>(alignment: Alignment = .center, @ViewBuilder content: () -> Overlay) -> some View {
#if IDECK_IOS14
        overlay(content(), alignment: alignment)
#else
        overlay(alignment: alignment, content: content)
#endif
    }

    /// `persistentSystemOverlays(_:)` (iOS 16): iPadOS 14 keeps the status bar
    /// and home indicator the view around it already hides.
    func ideckPersistentSystemOverlays(_ visibility: IDeckSystemOverlayVisibility) -> some View {
#if IDECK_IOS14
        self
#else
        persistentSystemOverlays(visibility == .hidden ? .hidden : .automatic)
#endif
    }
}

/// `Visibility` for `ideckPersistentSystemOverlays`.
enum IDeckSystemOverlayVisibility {
    case hidden, automatic
}

extension View {
    /// `foregroundStyle(_:)` (iOS 15) for a solid colour.
    func ideckForeground(_ color: Color) -> some View {
#if IDECK_IOS14
        foregroundColor(color)
#else
        foregroundStyle(color)
#endif
    }

    /// `foregroundStyle(.tint)` (iOS 15).
    func ideckForegroundTint() -> some View {
#if IDECK_IOS14
        foregroundColor(.accentColor)
#else
        foregroundStyle(.tint)
#endif
    }

    /// `tint(_:)` (iOS 15); iOS 14 sets the accent colour instead.
    func ideckTint(_ color: Color) -> some View {
#if IDECK_IOS14
        accentColor(color)
#else
        tint(color)
#endif
    }

    /// `.buttonStyle(.bordered)` (iOS 15).
    func ideckBorderedButton() -> some View {
#if IDECK_IOS14
        buttonStyle(IDeckBorderedButtonStyle())
#else
        buttonStyle(.bordered)
#endif
    }

    /// `.buttonStyle(.borderedProminent)` (iOS 15).
    func ideckProminentButton() -> some View {
#if IDECK_IOS14
        buttonStyle(IDeckBorderedButtonStyle(prominent: true))
#else
        buttonStyle(.borderedProminent)
#endif
    }

    /// `onChange(of:_:)` (iOS 17) for a handler that reads the new value only.
    /// `initial` calls the handler once on appear, as `initial: true` does.
    func ideckOnChange<V: Equatable>(of value: V, initial: Bool = false,
                                     _ action: @escaping (V) -> Void) -> some View {
#if IDECK_IOS14
        onChange(of: value, perform: action)
            .onAppear { if initial { action(value) } }
#else
        onChange(of: value, initial: initial) { _, newValue in action(newValue) }
#endif
    }

    /// `.task { }` (iOS 15).
    func ideckTask(priority: TaskPriority = .userInitiated,
                   _ action: @escaping @Sendable () async -> Void) -> some View {
        modifier(IDeckTaskModifier(id: 0, priority: priority, action: action))
    }

    /// `.task(id:)` (iOS 15), which runs the action again when the value changes.
    func ideckTask<ID: Equatable>(id value: ID, priority: TaskPriority = .userInitiated,
                                  _ action: @escaping @Sendable () async -> Void) -> some View {
        modifier(IDeckTaskModifier(id: value, priority: priority, action: action))
    }

    /// `.overlay { }` (iOS 15).
    func ideckOverlay<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
#if IDECK_IOS14
        overlay(content())
#else
        overlay(content: content)
#endif
    }

    /// `confirmationDialog` (iOS 15) with a list of actions, so one call renders
    /// the same dialog on both builds. iOS 14 shows an action sheet instead, and
    /// adds a Cancel button if the list has none.
    func ideckConfirmationDialog(_ title: String, isPresented: Binding<Bool>,
                                 message: String? = nil,
                                 actions: [IDeckDialogAction]) -> some View {
#if IDECK_IOS14
        var buttons: [ActionSheet.Button] = actions.map(\.alertButton)
        if !actions.contains(where: { $0.role == .cancel }) { buttons.append(.cancel(Text("Cancel"))) }
        return actionSheet(isPresented: isPresented) {
            ActionSheet(title: Text(title), message: message.map { Text($0) }, buttons: buttons)
        }
#else
        return confirmationDialog(title, isPresented: isPresented, titleVisibility: .visible) {
            ForEach(actions.indices, id: \.self) { index in
                Button(actions[index].title, role: actions[index].role.buttonRole) {
                    actions[index].action()
                }
            }
        } message: {
            if let message { Text(message) }
        }
#endif
    }

    /// `textInputAutocapitalization(_:)` (iOS 15). iPadOS 14 has no per-field
    /// API for it, so the keyboard keeps the user's own setting there.
    func ideckTextInputAutocapitalization(_ style: IDeckAutocapitalization = .never) -> some View {
#if IDECK_IOS14
        self
#else
        textInputAutocapitalization(style.style)
#endif
    }

    /// `textSelection(.enabled)` (iOS 15). Text cannot be selected on iPadOS 14.
    func ideckTextSelection() -> some View {
#if IDECK_IOS14
        self
#else
        textSelection(.enabled)
#endif
    }

    /// `searchable(text:prompt:)` (iOS 15). iPadOS 14 gets a field and a Search
    /// button in the navigation bar, because it has no search submit trigger.
    func ideckSearchable(text: Binding<String>, prompt: String,
                         onSubmit: @escaping () -> Void = {}) -> some View {
#if IDECK_IOS14
        toolbar {
            ToolbarItem(placement: .principal) {
                TextField(prompt, text: text).textFieldStyle(RoundedBorderTextFieldStyle())
            }
            ToolbarItem(placement: .navigationBarTrailing) { Button("Search", action: onSubmit) }
        }
#else
        searchable(text: text, prompt: prompt).onSubmit(of: .search, onSubmit)
#endif
    }

    /// `toolbarBackground(_:for:)` for the navigation bar: the material and its
    /// visibility (iOS 16). iPadOS 14 draws the system bar and needs neither.
    func ideckNavigationBarBackground(_ material: IDeckMaterial = .regular,
                                      visible: Bool) -> some View {
#if IDECK_IOS14
        self
#else
        toolbarBackground(material.material, for: .navigationBar)
            .toolbarBackground(visible ? .visible : .automatic, for: .navigationBar)
#endif
    }

    /// `scrollContentBackground(.hidden)` (iOS 16); a Form on iPadOS 14 keeps
    /// the system background.
    func ideckScrollContentBackgroundHidden() -> some View {
#if IDECK_IOS14
        self
#else
        scrollContentBackground(.hidden)
#endif
    }

    /// `contentTransition(.symbolEffect(.replace))` (iOS 17); iPadOS 14 swaps
    /// the symbol at once.
    func ideckSymbolReplace() -> some View {
#if IDECK_IOS14
        self
#else
        contentTransition(.symbolEffect(.replace))
#endif
    }

    /// `defaultScrollAnchor(.bottom)` (iOS 17); iPadOS 14 opens at the top.
    func ideckScrollToBottom() -> some View {
#if IDECK_IOS14
        self
#else
        defaultScrollAnchor(.bottom)
#endif
    }
}

/// The autocapitalisation settings the app uses, for `ideckTextInputAutocapitalization`.
enum IDeckAutocapitalization {
    case never, characters

#if !IDECK_IOS14
    var style: TextInputAutocapitalization {
        switch self {
        case .never: return .never
        case .characters: return .characters
        }
    }
#endif
}

/// One button of an `ideckConfirmationDialog`.
struct IDeckDialogAction {
    enum Role {
        case `default`, destructive, cancel
    }

    let title: String
    let role: Role
    let action: () -> Void

    init(_ title: String, role: Role = .default, _ action: @escaping () -> Void = {}) {
        self.title = title
        self.role = role
        self.action = action
    }
}

#if !IDECK_IOS14
private extension IDeckDialogAction.Role {
    var buttonRole: ButtonRole? {
        switch self {
        case .default: return nil
        case .destructive: return .destructive
        case .cancel: return .cancel
        }
    }
}

#else
/// iOS 14 has no bordered button style: a rounded fill in the accent colour,
/// which is what `.bordered` and `.borderedProminent` draw on iOS 15.
private struct IDeckBorderedButtonStyle: ButtonStyle {
    var prominent = false

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .padding(.horizontal, 12).padding(.vertical, 8)
            .background(RoundedRectangle(cornerRadius: 8)
                .fill(prominent ? Color.accentColor : Color.accentColor.opacity(0.12)))
            .foregroundColor(prominent ? .white : .accentColor)
            .opacity(configuration.isPressed ? 0.7 : 1)
    }
}
#endif

/// `.task` on iPadOS 14.4: start the work on appear and again when `id`
/// changes, and cancel it on disappear.
private struct IDeckTaskModifier<ID: Equatable>: ViewModifier {
    let id: ID
    let priority: TaskPriority
    let action: @Sendable () async -> Void
    @State private var task: Task<Void, Never>?

    func body(content: Content) -> some View {
#if IDECK_IOS14
        content
            .onAppear { start() }
            .onChange(of: id) { _ in start() }
            .onDisappear { task?.cancel(); task = nil }
#else
        content.task(id: id, priority: priority) { await action() }
#endif
    }

    private func start() {
        task?.cancel()
        task = Task(priority: priority) { await action() }
    }
}

/// `NavigationStack` (iOS 16) on iPadOS 14.4: a single-column `NavigationView`,
/// so it keeps the stack behaviour `NavigationStack` gives every other build
/// instead of the split arrangement `NavigationView` picks on iPad.
struct IDeckNavigationStack<Content: View>: View {
    private let content: () -> Content

    init(@ViewBuilder content: @escaping () -> Content) {
        self.content = content
    }

    var body: some View {
#if IDECK_IOS14
        NavigationView { content() }
            .navigationViewStyle(StackNavigationViewStyle())
#else
        NavigationStack { content() }
#endif
    }
}
