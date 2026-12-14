/* HEADER note */

class Box {
  public:
    int n;
    // DOC1 Starts at x.
    // DOC2 Never fails.
    Box(int x) {
        n = x;
    }
    int get() { return n; }
};
