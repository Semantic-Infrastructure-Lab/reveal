// HEADER note

struct Box;

impl Box {
    /// DOC1 Adds one.
    /// DOC2 Never fails.
    #[inline]
    fn documented(&self, x: i32) -> i32 { x + 1 }
}
