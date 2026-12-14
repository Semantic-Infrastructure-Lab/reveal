# HEADER note

class Box
  attr_reader :n
  # DOC1 Starts at x.
  # DOC2 Never fails.
  def initialize(x)
    @n = x
  end
  def get
    @n
  end
end
