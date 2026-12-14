# HEADER note

class Box:
    n = 0
    # DOC1 Starts at x.
    # DOC2 Never fails.
    def __init__(self, x):
        self.n = x
        self.m = x

    def get(self):
        return self.n
