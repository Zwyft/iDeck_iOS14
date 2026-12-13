// SPDX-License-Identifier: GPL-3.0-or-later
// Madeira Converter Exception: see LICENSE-EXCEPTION.md
//
// iOS 14 replacement for `.onGeometryChange` (iOS 18): report the view's frame
// in a coordinate space whenever layout moves it, including while the view is
// dragged. Use `.modifier(IDeckFrameReporter { frame in ... })`.

import SwiftUI

struct IDeckFramePreference: PreferenceKey {
    static let defaultValue: CGRect = .zero

    static func reduce(value: inout CGRect, nextValue: () -> CGRect) {
        value = nextValue()
    }
}

struct IDeckFrameReporter: ViewModifier {
    var space: CoordinateSpace = .global
    let report: (CGRect) -> Void

    func body(content: Content) -> some View {
        content
            .background(
                GeometryReader { proxy in
                    Color.clear.preference(key: IDeckFramePreference.self,
                                           value: proxy.frame(in: space))
                }
            )
            .onPreferenceChange(IDeckFramePreference.self) { report($0) }
    }
}
