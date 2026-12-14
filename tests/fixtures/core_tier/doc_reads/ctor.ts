// HEADER note

class Box {
  n: number = 0;
  /** DOC1 Starts at x.
   *  DOC2 Never fails. */
  constructor(x: number) {
    this.n = x;
  }
  get(): number { return this.n; }
}
