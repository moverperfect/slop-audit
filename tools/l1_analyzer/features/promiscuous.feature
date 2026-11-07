Feature: promiscuous — reading promiscuous state mutation, the class-held kind, in four languages
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # The collection half is specified in research/candidates/collecting-unmeasured-constructs.md
  # and is NOT built. A bare assignment inside a method, `total = value` with no receiver, is
  # either a write to the class's own field or a write to a local of the same name, and telling
  # the two apart needs the scope resolution this reader does not do. It is read as a local,
  # which is what it is far more often, so a class whose methods write their fields that way is
  # counted as exposing fewer mutators than it does.
  @undecidable @not-implemented
  Scenario: undecidable a method writing its class's field with no receiver in front of it
    Given a method containing an assignment whose left side is a bare name that is both a field of the enclosing class and a possible local
    When _written_fields requires a receiver and so counts the assignment as writing a local
    Then the class is recorded as exposing fewer public mutators than it does, and the shortfall is named rather than the count being published as complete
    And the parse-tree shape around it is offered for collection: node types and nesting, every leaf value stripped
    And the operator opts in for that run only, after the whole payload is printed rather than summarised
    But nothing leaves the machine when the operator declines, and the run says nothing further about it

  Scenario: _named reads a declaration's own name
    Given a class, method or field declaration
    When _named reads the child the grammar labels as the name
    Then it returns that name
    But a declaration the grammar gave no name comes back empty, and the callers skip it, because reading the node's text instead would return the whole declaration as if it were a name

  Scenario: _modifiers reads every modifier word a declaration carries
    Given a declaration
    When _modifiers collects the words from the declaration's modifier nodes
    Then it returns them as a set, so a caller can ask whether one is present without matching text
    But it reads the modifier nodes and never the declaration's text, because a field's text contains its initialiser and a field initialised to the word public would otherwise read as public

  Scenario: _is_public decides whether a member is reachable from outside its class
    Given a member declaration, the language's row, and the member's name
    When _is_public applies that language's rule
    Then a language that enforces access control is read from the modifier, and a member carrying no modifier at all is not public
    And a language that enforces nothing is read from the leading underscore
    But the rule applied travels onto every row, because the second is a convention rather than a rule and a reader comparing languages has to know which was used

  Scenario: _declared_names reads every name one field declaration introduces
    Given a field declaration
    When _declared_names walks its declarators
    Then it returns all of them, because one declaration can introduce several fields at once and counting it as one would undercount the state

  Scenario: _mutable_fields reads which of a class's fields can be written after construction
    Given a class, the language's row and that language's configuration
    When _mutable_fields reads each field declaration and its modifiers
    Then it returns the names of the fields nothing marks as fixed
    But a field the language marks immutable is left out, because it is a value the constructor fixed rather than state, and counting it would make every immutable class promiscuous

  Scenario: _written_fields reads which of its class's fields a method assigns to
    Given a method, its language and that language's configuration
    When _written_fields looks for assignments whose left side reaches a field through the object itself
    Then it returns the names of the fields written that way, which is how all four of these languages spell a write to the object's own state
    But an assignment to a bare name with no receiver is not counted, because inside a method it writes a local of that name far more often than the field, and the undecidable case above says what that costs

  Scenario: _takes_unbounded decides whether a method accepts a countably infinite set of values
    Given a method, the language's row and the language
    When _takes_unbounded reads each parameter's declared type against the types that accept an unbounded set
    Then one such parameter answers yes for the whole method, because one is enough to put the class beyond exhaustive testing and the question is about the method rather than a count of its parameters
    And a container's type parameters are ignored, so a list of orders is read as the list it is, since what it holds does not make it smaller
    And the leading colon comes off the type's text, because one of these four grammars hands back the whole annotation and the other three hand back the type alone
    But a parameter with no declared type at all counts as unbounded where the language does not enforce types, since it accepts anything the caller passes, and reading it as bounded would reward leaving the annotation off

  Scenario: _untyped_parameters finds a parameter the grammar recorded with no type node
    Given a method and its language
    When _untyped_parameters looks through the method's parameter list for a bare name
    Then it reports that the method has one, which the typed-parameter scan never sees because the grammar gives an unannotated parameter its own node type
    But the object's own receiver is not one of them, so a method taking nothing but self is not read as taking an untyped argument

  Scenario: _read_class reads one class's public methods that write its mutable state
    Given a class, its language and that language's configuration
    When _read_class finds the public members and what each writes
    Then it returns each one that writes at least one of the class's mutable fields, with what it writes and whether it takes an unbounded type
    And a property with a setter counts as one mutator, because to a caller that is what it is: a public method that writes a field, spelled shorter
    But where the language declares its fields, a write to something the class never declared is not its state and is left out, and where the language declares none every write to the object itself is, which is why one of these four finds its mutators from the writes alone

  Scenario: _classes finds every class declaration in the production tree
    Given the parsed production files and the language
    When _classes walks each file for that language's class declarations
    Then it yields all of them, nested ones included, because a class inside a class holds state of its own

  Scenario: _functions_touching counts the functions that reach a field those mutators write
    Given the parsed files, the language, its configuration and the fields those mutators write
    When _functions_touching counts the functions reaching any of them
    Then it returns that count against every function in the tree, because the registered mutable-state indicator is also a percentage of functions and the two are printed side by side
    And reading counts as touching, not only writing, because a function reading a field several public methods can change is a function whose result depends on which of them ran
    But a function is counted once however many of those fields it touches, since the number is a share of functions and not a tally of accesses

  Scenario: promiscuous_state reads promiscuous state mutation for one repository
    Given a repository and a language
    When promiscuous_state reads every class and counts the four numbers
    Then it returns the share of classes holding mutable fields and exposing two or more public methods that write them, the median count of those methods, the share of those classes taking an unbounded type, and the share of functions touching a field they write
    And two or more, because one public mutator admits one call order and the argument is about the permutations, so a class with a single mutator is not yet a combinatorial problem
    And the median is the n in n factorial, which is what says how large the problem is
    And every reading names the access-control rule its language was read under
    But a language nobody wrote the rule for is refused by name rather than scored, a repository whose files do not parse is refused, and a repository with no classes at all is told that there is no class-held state to read; and nothing here is confirmatory, because it was defined after collection began with no threshold set in advance, so no result can falsify it

  Scenario: _node_types reads one grammar's node types for one kind of construct
    Given a language and the kind of construct wanted
    When _node_types reads that key out of the language's grammar vocabulary
    Then it returns the node types that grammar spells it with
    And it is read through a plain mapping rather than by subscript, because the vocabulary declares each key optional and six call sites reading it by subscript cost six type escapes this repository's own gate counts against it
    But an absent key cannot be reached from here, because a language this module has no rule for is refused before any node type is read, and all four it has rules for declare every key asked about
