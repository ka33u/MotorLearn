import Foundation
import Vision

// Standalone helper. The worker supplies only a bounded, normalized page image.
guard CommandLine.arguments.count == 3 else { exit(2) }
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.recognitionLanguages = ["zh-Hans", "en-US"]
request.usesLanguageCorrection = true
do {
    let file = URL(fileURLWithPath: CommandLine.arguments[1])
    try VNImageRequestHandler(url: file).perform([request])
    var text = ""
    for line in (request.results ?? []).prefix(2000) {
        if let result = line.topCandidates(1).first {
            text += result.string + "\n"
        }
    }
    try text.write(toFile: CommandLine.arguments[2], atomically: true, encoding: .utf8)
} catch {
    // Don't print source paths or private document contents on failure.
    exit(1)
}
