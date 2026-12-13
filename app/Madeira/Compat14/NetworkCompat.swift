// NetworkCompat.swift — the async URLSession calls that need iOS 15.
//
// The app downloads Steam's runtime and its client archives with the async
// forms of URLSession. iPadOS 14 has only the completion-handler forms, so
// these wrappers give the call sites one name on both builds:
//
//     session.ideckData(for: request, delegate: d)
//     session.ideckDownload(from: url)
//     session.ideckDownload(from: url, delegate: d)
//
// On iPadOS 14 a per-task delegate is unavailable too (it is iOS 15), so the
// delegate given to `ideckDownload(from:delegate:)` becomes the delegate of a
// private copy of the session, and the download's temporary file is moved out
// of the way before the completion handler returns.

import Foundation

extension URLSession {
    /// `data(for:delegate:)`, which needs iOS 15.
    func ideckData(for request: URLRequest, delegate: URLSessionTaskDelegate? = nil) async throws -> (Data, URLResponse) {
#if IDECK_IOS14
        return try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<(Data, URLResponse), Error>) in
            dataTask(with: request) { data, response, error in
                if let error { return continuation.resume(throwing: error) }
                guard let data, let response else {
                    return continuation.resume(throwing: URLError(.badServerResponse))
                }
                continuation.resume(returning: (data, response))
            }.resume()
        }
#else
        return try await data(for: request, delegate: delegate)
#endif
    }

    /// `download(from:)`, which needs iOS 15.
    func ideckDownload(from url: URL) async throws -> (URL, URLResponse) {
#if IDECK_IOS14
        return try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<(URL, URLResponse), Error>) in
            downloadTask(with: url) { location, response, error in
                if let error { return continuation.resume(throwing: error) }
                guard let location, let response else {
                    return continuation.resume(throwing: URLError(.badServerResponse))
                }
                do {
                    continuation.resume(returning: (try URLSession.ideckKeep(location), response))
                } catch {
                    continuation.resume(throwing: error)
                }
            }.resume()
        }
#else
        return try await download(from: url)
#endif
    }

    /// `download(from:delegate:)`, which needs iOS 15.
    func ideckDownload(from url: URL, delegate: URLSessionDownloadDelegate) async throws -> (URL, URLResponse) {
#if IDECK_IOS14
        let task = URLSession(configuration: configuration, delegate: delegate, delegateQueue: nil)
        defer { task.invalidateAndCancel() }
        return try await withCheckedThrowingContinuation { (continuation: CheckedContinuation<(URL, URLResponse), Error>) in
            task.downloadTask(with: url) { location, response, error in
                if let error { return continuation.resume(throwing: error) }
                guard let location, let response else {
                    return continuation.resume(throwing: URLError(.badServerResponse))
                }
                do {
                    continuation.resume(returning: (try URLSession.ideckKeep(location), response))
                } catch {
                    continuation.resume(throwing: error)
                }
            }.resume()
        }
#else
        return try await download(from: url, delegate: delegate)
#endif
    }

    /// A completion-handler download is deleted when its handler returns, so the
    /// caller gets a copy under a new name it has to remove itself.
    static func ideckKeep(_ location: URL) throws -> URL {
        let kept = FileManager.default.temporaryDirectory
            .appendingPathComponent("ideck-download-" + UUID().uuidString)
        try FileManager.default.moveItem(at: location, to: kept)
        return kept
    }
}
