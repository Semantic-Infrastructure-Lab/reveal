// HEADER note

class Box {
    var n: Int
    /// DOC1 Starts at x.
    /// DOC2 Never fails.
    init(_ x: Int) {
        n = x
    }
    func get() -> Int { return n }
}
