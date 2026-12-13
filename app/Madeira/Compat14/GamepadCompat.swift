// SPDX-License-Identifier: GPL-3.0-or-later
// Madeira Converter Exception: see LICENSE-EXCEPTION.md
//
// iPadOS 14.4 compatibility. The DualSense and DualShock profiles arrived in
// iOS 14.5. On 14.4 a Sony pad arrives as a plain extended gamepad, and naming
// either class in the source would not compile.

import Foundation
import GameController

enum GamepadCompat {
    /// True when the pad is a DualSense or a DualShock. False on iPadOS 14.4 and
    /// earlier, where neither class exists.
    static func isSonyPad(_ pad: GCExtendedGamepad?) -> Bool {
        guard #available(iOS 14.5, *) else { return false }
        return pad is GCDualSenseGamepad || pad is GCDualShockGamepad
    }

    /// The DualSense or DualShock touchpad click. nil on iPadOS 14.4 and
    /// earlier, and for every pad without a touchpad.
    static func touchpadButton(_ pad: GCExtendedGamepad?) -> GCControllerButtonInput? {
        guard #available(iOS 14.5, *) else { return nil }
        return (pad as? GCDualSenseGamepad)?.touchpadButton ?? (pad as? GCDualShockGamepad)?.touchpadButton
    }
}
