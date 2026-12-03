Feature: paths — how many paths a function has, and how many of them a unit test can steer
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # The collection half is specified in research/candidates/collecting-unmeasured-constructs.md
  # and is NOT built. The construct this module cannot decide is a call: whether the function it
  # reaches returns something the arguments settle depends on that function's own body, and the
  # walk reads one function at a time. The module takes the reading that does not flatter the
  # code's testability where it can, and the reading that does where it cannot, and this is the
  # place it cannot.
  @undecidable @not-implemented
  Scenario: undecidable whether a called function returns a value the caller's arguments settle
    Given a decision reading the result of a call whose name is on no input list, with every argument settled by the caller's own parameters
    When reason_unsettled reads it
    Then it is recorded as unread rather than counted as settled, because the callee may read global state this walk never opened
    And the parse-tree shape around it is offered for collection: node types and nesting, every leaf value stripped
    And the operator opts in for that run only, after the whole payload is printed rather than summarised
    But nothing leaves the machine when the operator declines, and the run says nothing further about it

  Scenario: _field reads the first field a node has out of several spellings
    Given a node and the field names four grammars use for the same part
    When _field asks for each in order
    Then it returns the first the node actually carries
    But it returns nothing when the node is absent or carries none of them

  Scenario: _edge adds one arc to the graph
    Given a source control point and a target
    When _edge is asked to join them
    Then the arc is appended
    But nothing is appended when either end is absent, which is how control that does not fall through leaves no arc behind

  Scenario: _body_of finds the block a statement governs
    Given a loop, a branch arm or a passthrough statement
    When _body_of tries the body field names in order
    Then it returns the block that statement governs
    But it returns nothing for a statement with no body, and the caller then builds no arm

  Scenario: _decides finds the expression a branch or a loop reads to choose
    Given a while, an if or a for-each statement
    When _decides tries condition, then right, then value
    Then it returns the expression that decides which way control goes, and for a for-each that is the collection, because the collection decides how many times the loop runs
    But it returns nothing where the grammar gives the construct no condition node, and the branch is then settled by default

  Scenario: _block walks every statement of a block in order
    Given a block and the control point entering it
    When _block walks its statements
    Then each statement moves the control point on, and the point after the last is returned
    But a statement the vocabulary marks as noise is stepped over, and control that stops returns nothing

  Scenario: _arm builds one arm of a branch whether or not it is a block
    Given the consequence of an if, which a language writes as a block or as a lone statement
    When _arm reads its node type
    Then a block is walked as a block and anything else is built as one statement
    But reading a lone statement's children as statements would walk into a call's arguments, which is the defect this function exists to prevent

  Scenario: _statement adds one statement's control flow to the graph
    Given a statement and the control point entering it
    When _statement matches its node type against the language's vocabulary
    Then a return or a throw leaves for the exit, a break leaves for the loop's end, a continue closes the loop, and a branch, a loop or a switch builds its own structure
    But anything else is straight-line and leaves the control point where it was, which is what a call to the function itself is

  Scenario: _conditional builds a branch and records the decision it turns on
    Given an if statement and the control point entering it
    When _conditional builds its arms
    Then the decision is recorded at that control point with its condition and its line, each arm leaves from it, and the arms that fall through rejoin at one merge
    And an else hung off the statement and an else held in a field are both read, because the four grammars spell it both ways
    But an if with no else gets an arc straight to the merge, which is the arm nobody wrote

  Scenario: _loop builds a loop as two ways through itself
    Given a while, a for or a for-each statement
    When _loop builds it
    Then the header carries the decision, one arc enters the body and one skips it, and the arc closing the loop is recorded as a back edge beside the point just after the loop
    But a body that cannot fall through closes no loop, and the back edge is not recorded

  Scenario: _switch builds one arm per case and records what the switch reads
    Given a switch or a match statement
    When _switch builds its cases
    Then each case leaves the same control point and rejoins at one merge, and an arc for no case matching is added beside them
    And a break inside a case leaves the switch in Java, C# and TypeScript, and leaves the enclosing loop in Python, because a match has no break of its own
    But a switch with no case at all adds nothing and leaves control where it was

  Scenario: control_flow returns one function body's whole graph
    Given a function body and a language vocabulary
    When control_flow walks it
    Then it returns the arcs, the back edges with the point each one should reach instead, and every decision keyed by the control point it leaves from

  Scenario: acyclic_edges closes every loop rather than cycling it
    Given a graph holding back edges
    When acyclic_edges rewrites them
    Then each back edge to a loop header becomes an edge to the point after that loop
    And the graph has no cycle left, so a loop offers two ways through itself and a path count exists

  Scenario: _count_to_exit counts the ways from entry to exit in one pass
    Given an acyclic graph and the set of control points no test can steer
    When _count_to_exit walks it in topological order
    Then each point takes the sum of its predecessors and the exit's total is returned, with arbitrary-precision integers holding it and nothing enumerated
    And a blocked point keeps its incoming arcs and loses its outgoing ones, so no path through it reaches the exit
    But a graph where a cycle survived returns zero, because a count taken from a walk that did not finish is a number with no claim behind it

  Scenario: count_paths counts a function's paths with its loops closed
    Given a control flow graph and the blocked control points
    When count_paths reads it
    Then it rewrites the loops and returns the number of ways from entry to exit
    But a body with no arc at all is one way through, not none

  Scenario: _text reads a node's source
    Given a parse node
    When _text asks for its text
    Then the source is decoded, with any byte the encoding rejects replaced rather than raising
    But a node whose source buffer has gone reads as empty, and an empty name is one the walk does not know

  Scenario: _reason_here says what one node settles and which of its parts remain
    Given one node of an expression
    When _reason_here reads its type
    Then it returns the reason that node gives, or no reason and the parts still to be read
    And a literal and a parameter give no reason and no parts, which is what settling means here
    But a node type the vocabulary does not carry gives unreadable, and the walk stops there

  Scenario: _called_name reads the bare name of the function a call reaches
    Given a call in any of the four languages
    When _called_name follows the callee field that grammar uses
    Then a plain call gives its own name and a method call gives the method's
    But a call whose callee the grammar does not name gives an empty name, which is on no input list

  Scenario: _reads_the_world says whether a call takes its value from outside the function
    Given a call and the language's two input lists
    When _reads_the_world tries the whole dotted name first and then the bare one
    Then os.environ.get reads the world and the get of a dictionary beside it does not
    But an ambiguous bare name is on no list, because counting it would say the code cannot be tested on the strength of a method name

  Scenario: _call_reads yields the parts of a call whose values decide its result
    Given a call with a receiver and arguments
    When _call_reads walks it
    Then the receiver and every argument are yielded
    But the callee's own name is not, because reading len as a value would make every call unsettled on the name of the function being called

  Scenario: reason_unsettled says why an expression is not settled by the arguments
    Given an expression, the bindings made so far, the fields the class writes and the module names L1.18 found mutable
    When reason_unsettled walks it depth first over an explicit stack, never by calling itself
    Then a literal and a parameter settle it, a field another method writes gives field, a module-mutable name gives global, a call that reads the world gives input, and a composite gives the first reason its parts give
    And a module-level name L1.18 did not find mutable settles it, because a frozen constant, an imported module and a class are not state a writer can change
    And the leftmost reason is the one reported, because the parts are read in source order
    But a node type the vocabulary does not carry gives unreadable, whatever its depth, because an explicit stack has no ceiling the audited file can set

  Scenario: _bind records why a name is or is not settled
    Given an assignment target and the reason its right side gave
    When _bind walks the target over an explicit stack
    Then every name in it takes that reason
    But a target holding no name binds nothing

  Scenario: track_names carries the bindings forward through a block
    Given a block, the bindings so far and the reason a loop imposes on what is assigned inside it
    When track_names walks it over an explicit stack, never by calling itself
    Then an assignment carries its right side's reason to its left, and a loop binds its variable from what it runs over
    And a loop whose run length no argument fixes marks everything assigned inside it accumulated, however settled the right sides are
    But anything else is read for what it contains, because a language wraps an assignment in a statement node of its own

  Scenario: _push_statements queues a node's children so they are read in source order
    Given the statements a block or a loop body holds and the reason in force where they sit
    When _push_statements queues them
    Then they go on last first, so they come off the stack in the order they were written
    But a node with no children queues nothing

  Scenario: _parameter_names starts the bindings from the function's own parameters
    Given a function declaration in any of the four languages
    When _parameter_names reads its parameter list
    Then every parameter is bound as settled, which is what a unit test of the function supplies
    But a parameter whose name the grammar holds under a different field is found by its identifier instead

  Scenario: function_paths reads one function's total, its steerable paths and the share
    Given a function, its body, the fields its class writes and the module names L1.18 found mutable
    When function_paths counts
    Then it returns the total, the count a unit test can steer, the share, and every unsteerable decision with its shape, its line and its source
    And a function whose first decision cannot be steered reads zero, which is the finding and not a failure of the walk
    But a function whose graph kept a cycle is returned as unread, and it contributes nothing to a repository's totals rather than contributing a zero that would read as a finding

  Scenario: _written_by_class maps each function to the fields its own class writes
    Given a parsed file
    When _written_by_class reads its classes
    Then every function inside a class is mapped to the fields that class assigns anywhere, through the same reader L1.18p uses
    But a function in no class is mapped to nothing, and `self` then settles whatever it reaches

  Scenario: path_shares reads one repository's share of steerable paths
    Given a checkout and one of the four languages
    When path_shares reads its production source
    Then it returns the repository's own steerable paths over its own total paths, the share of its functions that are fully steerable, the share with none, the count read, the count it could not read, and a tally of the four shapes
    And it returns what share of those paths its single largest function holds, and the middle function's own share, because a sum that one function sets is not a reading of the repository
    And nothing in the repository is installed, built or executed, so the reading is the same on any machine
    But a language with no control-flow vocabulary is refused by name rather than scored
