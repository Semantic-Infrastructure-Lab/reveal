<?php
// HEADER note

class Box {
    public $n;
    /** DOC1 Starts at x.
     *  DOC2 Never fails. */
    public function __construct($x) {
        $this->n = $x;
    }
    public function get() { return $this->n; }
}
