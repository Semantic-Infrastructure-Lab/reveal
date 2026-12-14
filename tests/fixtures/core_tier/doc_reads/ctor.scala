// HEADER note

class Box(var n: Int) {
  /** DOC1 Starts at x.
   *  DOC2 Never fails. */
  def this() = {
    this(0)
  }
  def get(): Int = n
}
