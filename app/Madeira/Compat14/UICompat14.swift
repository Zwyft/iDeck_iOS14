//
//  UICompat14.swift
//  Madeira
//
//  View types and modifiers the iPadOS 14.4 build cannot use directly. Each one
//  calls the real API on every other build, so the iOS 17+ app is unchanged;
//  the IDECK_IOS14 build gets the closest iOS 14 equivalent instead.
//

import Combine
import Foundation
import SwiftUI
import UIKit

// MARK: - Material

/// The materials the app uses, named so one enum covers both builds.
enum IDeckMaterial {
    case regular, ultraThin
}

/// `Material` (iOS 15) on iPadOS 14: a UIKit blur view.
struct IDeckBlur: UIViewRepresentable {
    var style: UIBlurEffect.Style = .systemMaterial

    func makeUIView(context: Context) -> UIVisualEffectView {
        let view = UIVisualEffectView(effect: UIBlurEffect(style: style))
        view.isUserInteractionEnabled = false
        return view
    }

    func updateUIView(_ view: UIVisualEffectView, context: Context) {
        view.effect = UIBlurEffect(style: style)
    }
}

extension IDeckMaterial {
#if IDECK_IOS14
    var blurStyle: UIBlurEffect.Style {
        switch self {
        case .regular: return .systemMaterial
        case .ultraThin: return .systemUltraThinMaterial
        }
    }
#else
    var material: Material {
        switch self {
        case .regular: return .regularMaterial
        case .ultraThin: return .ultraThinMaterial
        }
    }
#endif
}

extension View {
    /// `.background(.regularMaterial)` (iOS 15).
    func ideckMaterialBackground(_ material: IDeckMaterial = .regular) -> some View {
#if IDECK_IOS14
        background(IDeckBlur(style: material.blurStyle))
#else
        background(material.material)
#endif
    }

    /// `.background(.regularMaterial, in: shape)` (iOS 15).
    func ideckMaterialBackground<S: Shape>(_ material: IDeckMaterial = .regular,
                                           in shape: S) -> some View {
#if IDECK_IOS14
        background(IDeckBlur(style: material.blurStyle).clipShape(shape))
#else
        background(material.material, in: shape)
#endif
    }
}

// MARK: - Shapes

/// `AnyShape` (iOS 16) on iPadOS 14: a shape kept as its path.
struct IDeckAnyShape: Shape {
    private let pathOf: (CGRect) -> Path

    init<S: Shape>(_ shape: S) {
        pathOf = { shape.path(in: $0) }
    }

    func path(in rect: CGRect) -> Path { pathOf(rect) }
}

// MARK: - Labeled content

/// `LabeledContent` (iOS 16): a title with a value on the trailing edge.
struct IDeckLabeledContent<Content: View>: View {
    private let title: String
    private let content: Content

    /// A row with a text value, in the secondary colour as the system draws it.
    init(_ title: String, value: String) where Content == Text {
        self.title = title
        self.content = Text(value).foregroundColor(.secondary)
    }

    /// A row with any view on the trailing edge.
    init(_ title: String, @ViewBuilder content: () -> Content) {
        self.title = title
        self.content = content()
    }

    var body: some View {
#if IDECK_IOS14
        HStack(spacing: 12) {
            Text(title)
            content.frame(maxWidth: .infinity, alignment: .trailing)
        }
#else
        LabeledContent(title) { content }
#endif
    }
}

// MARK: - Async image

/// The phases of `IDeckAsyncImage`, like `AsyncImagePhase` (iOS 15).
enum IDeckAsyncImagePhase {
    case empty
    case success(Image)
    case failure
}

/// Loads one image URL off the main thread, for the iPadOS 14 build.
final class IDeckImageLoader: ObservableObject {
    @Published private(set) var phase: IDeckAsyncImagePhase = .empty
    private var task: URLSessionDataTask?
    private var requested: URL?

    func load(_ url: URL?) {
        guard let url else {
            requested = nil
            phase = .empty
            return
        }
        guard url != requested else { return }
        requested = url
        task?.cancel()
        phase = .empty
        task = URLSession.shared.dataTask(with: url) { [weak self] data, _, _ in
            DispatchQueue.main.async {
                guard let self else { return }
                if let data, let image = UIImage(data: data) {
                    self.phase = .success(Image(uiImage: image))
                } else {
                    self.phase = .failure
                }
            }
        }
        task?.resume()
    }
}

/// `AsyncImage(url:) { phase in }` (iOS 15).
struct IDeckAsyncImage<Content: View>: View {
    private let url: URL?
    private let build: (IDeckAsyncImagePhase) -> Content
    @StateObject private var loader = IDeckImageLoader()

    init(url: URL?, @ViewBuilder content: @escaping (IDeckAsyncImagePhase) -> Content) {
        self.url = url
        self.build = content
    }

    var body: some View {
#if IDECK_IOS14
        build(loader.phase)
            .onAppear { loader.load(url) }
            .onChange(of: url) { _ in loader.load(url) }
#else
        AsyncImage(url: url) { phase in
            switch phase {
            case .empty: build(.empty)
            case .success(let image): build(.success(image))
            case .failure: build(.failure)
            @unknown default: build(.empty)
            }
        }
#endif
    }
}

/// `AsyncImage(url:) { image in } placeholder: { }` (iOS 15).
struct IDeckAsyncImageWithPlaceholder<Content: View, Placeholder: View>: View {
    private let url: URL?
    private let content: (Image) -> Content
    private let placeholder: () -> Placeholder

    init(url: URL?, @ViewBuilder content: @escaping (Image) -> Content,
         @ViewBuilder placeholder: @escaping () -> Placeholder) {
        self.url = url
        self.content = content
        self.placeholder = placeholder
    }

    var body: some View {
        IDeckAsyncImage(url: url) { phase in
            if case .success(let image) = phase { content(image) } else { placeholder() }
        }
    }
}

// MARK: - Share

/// `ShareLink` (iOS 16) as a button, with the system share sheet on iPadOS 14.
struct IDeckShareLink<Label: View>: View {
    let item: URL
    private let label: () -> Label
    @State private var sharing = false

    init(item: URL, @ViewBuilder label: @escaping () -> Label) {
        self.item = item
        self.label = label
    }

    var body: some View {
#if IDECK_IOS14
        Button { sharing = true } label: { label() }
            .sheet(isPresented: $sharing) { ActivitySheet(items: [item]) }
#else
        ShareLink(item: item, label: label)
#endif
    }
}

// MARK: - Empty state

/// `ContentUnavailableView` (iOS 17): a symbol, a title and a line of text.
struct IDeckContentUnavailableView: View {
    let title: String
    let systemImage: String
    let description: Text?

    init(_ title: String, systemImage: String, description: Text? = nil) {
        self.title = title
        self.systemImage = systemImage
        self.description = description
    }

    var body: some View {
#if IDECK_IOS14
        VStack(spacing: 10) {
            Image(systemName: systemImage)
                .font(.system(size: 46, weight: .regular))
                .foregroundColor(.secondary)
            Text(title).font(.title3.weight(.semibold)).multilineTextAlignment(.center)
            if let description {
                description.foregroundColor(.secondary).multilineTextAlignment(.center)
            }
        }
        .frame(maxWidth: .infinity).padding(24)
#else
        ContentUnavailableView(title, systemImage: systemImage, description: description)
#endif
    }
}

// MARK: - Row actions and return key

extension View {
    /// `swipeActions(_:)` (iOS 15): iPadOS 14 offers the same buttons on a long
    /// press instead.
    func ideckRowActions<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
#if IDECK_IOS14
        contextMenu { content() }
#else
        swipeActions { content() }
#endif
    }

    /// `submitLabel(_:)` (iOS 15). iPadOS 14 shows the keyboard's own return key.
    func ideckSubmitLabel(_ label: IDeckSubmitLabel) -> some View {
#if IDECK_IOS14
        self
#else
        submitLabel(label.submitLabel)
#endif
    }

    /// `.controlSize(.large)` (iOS 15). iPadOS 14 keeps the style's own size.
    func ideckLargeControl() -> some View {
#if IDECK_IOS14
        self
#else
        controlSize(.large)
#endif
    }
}

/// The return key labels the app uses, for `ideckSubmitLabel`.
enum IDeckSubmitLabel {
    case next, go

#if !IDECK_IOS14
    var submitLabel: SubmitLabel {
        switch self {
        case .next: return .next
        case .go: return .go
        }
    }
#endif
}

// MARK: - Buttons

/// `Button(_:role: .destructive)` (iOS 15). iPadOS 14 has no button roles, so
/// the button is plain there; in a swipe or a menu it looks the same.
struct IDeckDestructiveButton<Label: View>: View {
    private let label: Label
    private let action: () -> Void

    init(_ title: String, action: @escaping () -> Void) where Label == Text {
        self.label = Text(title)
        self.action = action
    }

    init(action: @escaping () -> Void, @ViewBuilder label: () -> Label) {
        self.label = label()
        self.action = action
    }

    var body: some View {
#if IDECK_IOS14
        Button(action: action) { label }
#else
        Button(role: .destructive, action: action) { label }
#endif
    }
}

/// `Button(_:systemImage:action:)` (iOS 17): a title with a symbol, as a button.
struct IDeckSystemImageButton: View {
    private let title: String
    private let systemImage: String
    private let action: () -> Void

    init(_ title: String, systemImage: String, action: @escaping () -> Void) {
        self.title = title
        self.systemImage = systemImage
        self.action = action
    }

    var body: some View {
#if IDECK_IOS14
        Button(action: action) { Label(title, systemImage: systemImage) }
#else
        Button(title, systemImage: systemImage, action: action)
#endif
    }
}

// MARK: - Alert

extension View {
    /// `alert(_:isPresented:)` (iOS 15) with a list of buttons. An iPadOS 14
    /// alert holds one action and a cancel button; with more actions it shows an
    /// action sheet, which holds any number.
    func ideckAlert(_ title: String, isPresented: Binding<Bool>, message: String? = nil,
                    actions: [IDeckDialogAction]) -> some View {
#if IDECK_IOS14
        let doing = actions.filter { $0.role != .cancel }
        let cancel = actions.first { $0.role == .cancel }
        if doing.count > 1 {
            return AnyView(ideckConfirmationDialog(title, isPresented: isPresented,
                                                  message: message, actions: actions))
        }
        if let only = doing.first {
            return AnyView(alert(isPresented: isPresented) {
                Alert(title: Text(title), message: message.map { Text($0) },
                      primaryButton: only.alertButton,
                      secondaryButton: cancel?.alertButton ?? .cancel())
            })
        }
        return AnyView(alert(isPresented: isPresented) {
            Alert(title: Text(title), message: message.map { Text($0) },
                  dismissButton: cancel?.alertButton ?? .cancel())
        })
#else
        return alert(title, isPresented: isPresented) {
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
}

#if IDECK_IOS14
extension IDeckDialogAction {
    /// The `Alert.Button` for this action. `ActionSheet.Button` is the same type.
    var alertButton: Alert.Button {
        switch role {
        case .default: return .default(Text(title), action: action)
        case .destructive: return .destructive(Text(title), action: action)
        case .cancel: return .cancel(Text(title), action: action)
        }
    }
}
#endif

// MARK: - Colours

extension Color {
    /// `Color(uiColor:)` (iOS 15).
    static func ideckUI(_ color: UIColor) -> Color {
#if IDECK_IOS14
        Color(color)
#else
        Color(uiColor: color)
#endif
    }
}

// MARK: - Background fill

extension View {
    /// `.background(_:in:)` (iOS 15) for a solid colour.
    func ideckBackground<S: Shape>(_ color: Color, in shape: S) -> some View {
#if IDECK_IOS14
        background(shape.fill(color))
#else
        background(color, in: shape)
#endif
    }
}

// MARK: - Toolbar placement

extension ToolbarItemPlacement {
    /// `.topBarLeading` (iOS 17) on iPadOS 14: `.navigationBarLeading`.
    static var ideckLeading: ToolbarItemPlacement {
#if IDECK_IOS14
        .navigationBarLeading
#else
        .topBarLeading
#endif
    }

    /// `.topBarTrailing` (iOS 17) on iPadOS 14: `.navigationBarTrailing`.
    static var ideckTrailing: ToolbarItemPlacement {
#if IDECK_IOS14
        .navigationBarTrailing
#else
        .topBarTrailing
#endif
    }
}

// MARK: - Focus and submit

#if IDECK_IOS14
extension View {
    /// `focused(_:)` (iOS 15). iPadOS 14 has no focus API, so nothing happens.
    func ideckFocused(_ binding: Binding<Bool>) -> some View { self }

    /// `focused(_:equals:)` (iOS 15). iPadOS 14 has no focus API.
    func ideckFocused<Value: Hashable>(_ binding: Binding<Value?>, equals value: Value) -> some View { self }
}
#else
extension View {
    func ideckFocused(_ binding: FocusState<Bool>.Binding) -> some View {
        focused(binding)
    }

    func ideckFocused<Value: Hashable>(_ binding: FocusState<Value?>.Binding, equals value: Value) -> some View {
        focused(binding, equals: value)
    }
}
#endif

extension View {
    /// `onSubmit(_:)` (iOS 15). iPadOS 14 has no return-key action.
    func ideckOnSubmit(_ action: @escaping () -> Void) -> some View {
#if IDECK_IOS14
        self
#else
        onSubmit(action)
#endif
    }
}

// MARK: - Timeline

/// `TimelineView` (iOS 15), with the schedule the app uses.
struct IDeckTimeline<Content: View>: View {
    enum Schedule {
        case animation(interval: Double, paused: Bool)
        case periodic(interval: Double)
    }

    private let schedule: Schedule
    private let content: (Date) -> Content

    /// `TimelineView(.animation(minimumInterval:paused:))`.
    init(interval: Double, paused: Bool, @ViewBuilder content: @escaping (Date) -> Content) {
        self.schedule = .animation(interval: interval, paused: paused)
        self.content = content
    }

    /// `TimelineView(.periodic(from: .now, by:))`.
    init(periodicEvery interval: Double, @ViewBuilder content: @escaping (Date) -> Content) {
        self.schedule = .periodic(interval: interval)
        self.content = content
    }

    var body: some View {
#if IDECK_IOS14
        switch schedule {
        case .animation(let interval, let paused):
            IDeckTicker(interval: interval, paused: paused, content: content)
        case .periodic(let interval):
            IDeckTicker(interval: interval, paused: false, content: content)
        }
#else
        switch schedule {
        case .animation(let interval, let paused):
            TimelineView(.animation(minimumInterval: interval, paused: paused)) { timeline in
                content(timeline.date)
            }
        case .periodic(let interval):
            TimelineView(.periodic(from: .now, by: interval)) { timeline in
                content(timeline.date)
            }
        }
#endif
    }
}

#if IDECK_IOS14
/// Redraws its content on a timer, the way `TimelineView` does on iOS 15.
private struct IDeckTicker<Content: View>: View {
    let interval: Double
    let paused: Bool
    let content: (Date) -> Content
    @State private var date = Date()

    var body: some View {
        content(date)
            .onReceive(Timer.publish(every: interval, on: .main, in: .common).autoconnect()) { now in
                if !paused { date = now }
            }
    }
}
#endif

// MARK: - Fitting layouts

/// `ViewThatFits(in: .horizontal)` (iOS 16) with two layouts. iPadOS 14 uses
/// the first one.
struct IDeckViewThatFits<First: View, Second: View>: View {
    private let first: First
    private let second: Second

    init(@ViewBuilder content: () -> TupleView<(First, Second)>) {
        let pair = content().value
        first = pair.0
        second = pair.1
    }

    var body: some View {
#if IDECK_IOS14
        first
#else
        ViewThatFits(in: .horizontal) {
            first
            second
        }
#endif
    }
}

// MARK: - Dismiss

#if IDECK_IOS14
/// The value `@Environment(\.dismiss)` reads on iPadOS 14: the presentation
/// mode. Call sites stay as they are, because this can be called the same way.
struct IDeckDismissAction {
    private let perform: () -> Void

    init(_ perform: @escaping () -> Void) { self.perform = perform }

    func callAsFunction() { perform() }
}

extension EnvironmentValues {
    /// `\.dismiss` (iOS 15) on iPadOS 14.
    var dismiss: IDeckDismissAction {
        IDeckDismissAction { presentationMode.wrappedValue.dismiss() }
    }
}
#endif

// MARK: - Line limit

extension View {
    /// `lineLimit(_:)` with a range (iOS 16). iPadOS 14 keeps the upper bound.
    func ideckLineLimit(_ range: ClosedRange<Int>) -> some View {
#if IDECK_IOS14
        lineLimit(range.upperBound)
#else
        lineLimit(range)
#endif
    }
}

extension Color {
    /// `.tertiary` arrived in iOS 15; `tertiaryLabel` is the iOS 13 UIColor.
    static var ideckTertiary: Color {
#if IDECK_IOS14
        Color(UIColor.tertiaryLabel)
#else
        .tertiary
#endif
    }
}

extension Font {
    /// `monospacedDigit()` (iOS 15); iPadOS 14 keeps the plain font.
    func ideckMonospacedDigit() -> Font {
#if IDECK_IOS14
        self
#else
        monospacedDigit()
#endif
    }
}

extension View {
    /// `monospacedDigit()` (iOS 15); iPadOS 14 keeps the plain font.
    func ideckMonospacedDigit() -> some View {
#if IDECK_IOS14
        self
#else
        monospacedDigit()
#endif
    }

    /// `mask(alignment:_:)` (iOS 15): the 14 build uses `mask(_:)`.
    func ideckMask<Mask: View>(@ViewBuilder _ mask: () -> Mask) -> some View {
#if IDECK_IOS14
        self.mask(mask())
#else
        self.mask { mask() }
#endif
    }

    /// `pickerStyle(.navigationLink)` (iOS 16): a menu holds the choices on 14.
    func ideckNavigationLinkPickerStyle() -> some View {
#if IDECK_IOS14
        pickerStyle(MenuPickerStyle())
#else
        pickerStyle(.navigationLink)
#endif
    }
}

extension URL {
    /// `URL.documentsDirectory` (iOS 16).
    static var ideckDocumentsDirectory: URL {
        FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
    }
}

/// `Date.formatted(date: .abbreviated, time: .shortened)` (iOS 15).
func ideckAbbreviatedDate(_ date: Date) -> String {
#if IDECK_IOS14
    let formatter = DateFormatter()
    formatter.dateStyle = .medium
    formatter.timeStyle = .short
    return formatter.string(from: date)
#else
    return date.formatted(date: .abbreviated, time: .shortened)
#endif
}

/// `Date.formatted(date: .abbreviated, time: .omitted)` (iOS 15).
func ideckAbbreviatedDay(_ date: Date) -> String {
#if IDECK_IOS14
    let formatter = DateFormatter()
    formatter.dateStyle = .medium
    formatter.timeStyle = .none
    return formatter.string(from: date)
#else
    return date.formatted(date: .abbreviated, time: .omitted)
#endif
}

/// `Date.formatted(.relative(presentation: .named))` (iOS 15): a relative date
/// such as "yesterday" in words.
func ideckRelativeDate(_ date: Date) -> String {
#if IDECK_IOS14
    let formatter = RelativeDateTimeFormatter()
    formatter.unitsStyle = .full
    return formatter.localizedString(for: date, relativeTo: Date())
#else
    return date.formatted(.relative(presentation: .named))
#endif
}

/// `Task.sleep(for: .seconds(_))` (iOS 16): the nanosecond call on iPadOS 14.
func ideckSleep(seconds: Double) async throws {
#if IDECK_IOS14
    try await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
#else
    try await Task.sleep(for: .seconds(seconds))
#endif
}
