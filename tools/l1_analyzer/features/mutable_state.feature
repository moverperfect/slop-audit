Feature: mutable_state — L1.18, the share of functions that reference unbounded external mutable state
  One scenario per function. The scenario names the single behaviour the function
  stands on, so the count of scenarios is this module's directly-counted
  function-point size (honest-gherkin section 9).

  # The undecidable case. Every feature carries exactly one, and the gate requires it, because
  # a measure that meets a construct it has no rule for must say so rather than return a verdict.
  # The collection half is specified in research/candidates/collecting-unmeasured-constructs.md
  # and is NOT built. Today the candidate walk reads a root child and one level below it, so a
  # binding made inside a function body never becomes a name, and the closure that mutates it
  # is counted in the denominator as a function that touched no state at all.
  @undecidable @not-implemented
  Scenario: undecidable a mutable binding declared inside a function and captured by a closure
    Given a file whose only mutable state is a function-local accumulator that a nested closure rebinds, holds captured, or carries as a default argument
    When analyze_mutable_state parses the file and looks for its module mutable names
    Then it is recorded as unread rather than scored zero percent under the healthy band, so a zero means read-and-clean and never not-looked-at
    And the parse-tree shape around it is offered for collection: node types and nesting, every leaf value stripped
    And the operator opts in for that run only, after the whole payload is printed rather than summarised
    But nothing leaves the machine when the operator declines, and the run says nothing further about it

  Scenario: _py_is_type_expression recognises a right-hand side that is nothing but a type
    Given the right-hand side of a Python module-level binding
    When _py_is_type_expression asks whether it names a type and nothing else
    Then it answers yes for a bare name, a dotted name, a subscripted name, and a union of those, recursing into both sides of a union
    But a call, a container literal or anything else answers no

  # It cannot tell a type alias from an alias of a value, so binding one name to another is dropped as though it were a type.
  Scenario: _py_is_type_alias drops a binding that only names a type
    Given a Python module-level binding and its right-hand side
    When _py_is_type_alias checks the annotation for the alias marker and then the right-hand side for a pure type expression
    Then it answers yes for either, and the binding leaves the mutable set
    But binding one name to another name, or to a dotted attribute, satisfies the same test, so aliasing a value at module scope is silently excused as a type alias

  Scenario: _py_is_empty_container recognises an accumulator seed
    Given the right-hand side of a Python binding
    When _py_is_empty_container looks for the empty form of a mutable container
    Then it answers yes for an empty dictionary or list literal, and for a no-argument call to one of the eight named mutable container constructors
    But an immutable container answers no, because it cannot accumulate, and so does a container seeded with contents already in it

  # An upper-case name is a constant unless it is seeded EMPTY, so a pre-filled upper-case dictionary that later grows is never counted.
  Scenario: _module_mutables_python decides which Python module bindings are state
    Given the candidate module-level bindings of one Python file and the language's receiver keyword
    When _module_mutables_python reads each binding's name from the assignment's own left-hand field
    Then it returns every lower-case binding as mutable state, and an upper-case one only when it is seeded with an empty container
    But it skips a target that is not a plain identifier, skips the double-underscore metadata names, skips type aliases, and never reads a string literal or an annotation tail as though it were source

  Scenario: _module_mutables_by_specifier keeps only the declarations that say they are mutable
    Given the candidate top-level declarations of one Rust file
    When _module_mutables_by_specifier looks for the mutability keyword among each declaration's own children
    Then it returns the names of only those declarations, read from the declaration's identifier child so the type token is never mistaken for the name
    But a constant and a plain immutable static are excluded on the merits, and a declaration carrying the keyword with no identifier child yields nothing


  Scenario: _deep_nodes collects nodes of given kinds at any depth
    Given a parse-tree root and the node kinds wanted
    When _deep_nodes walks the whole tree in source order
    Then it returns every node of those kinds however deeply it sits
    But it is used for record fields only, because running it over a language's whole assignment vocabulary would harvest function locals and report them as module state

  Scenario: _declared_modifiers reads the modifier words on one field declaration
    Given one field declaration from Java or C#
    When _declared_modifiers collects the modifier children and splits their text on whitespace
    Then it returns the set of modifier words on that declaration, reading both the language that groups them into one node and the language that repeats a node per word
    But a property expressed as an annotation rather than a keyword is not among them

  # The C# configuration lists field declarations only, so an auto-property, which holds state as surely as a field does, is invisible here.
  Scenario: _module_mutables_class_fields treats a non-final field as the state of a Java or C# file
    Given a parsed Java or C# file, its language configuration, and the classes the repository declares
    When _module_mutables_class_fields walks to any depth for field declarations only and reads each one's declared modifiers
    Then it returns the names of the fields not declared immutable, taken from the declarators so one declaration of several slots yields several names
    And a field the source does declare immutable is returned as well where the type it names can still change, because final fixes the reference and says nothing about the object the reference reaches
    And mutability is read from the keyword the source already carries, never guessed from the name's casing
    But the walk never covers the wider assignment vocabulary, which is what keeps method locals out

  Scenario: repo_class_types collects the classes one repository declares, by name
    Given the parsed files of a repository and the language configuration
    When repo_class_types walks every file for the language's class declaration types
    Then it returns a mapping from each declared name to every declaration of that name, which is what lets a field's type be decided by reading the class rather than guessed from the name
    And a nested class is collected too, since a field may name one
    But a name two files both declare keeps both declarations and changes if either does, because keeping whichever one the file walk reached first made junit4's reading depend on directory order and made the Python and Rust readers disagree about 20 of its 1542 functions

  Scenario: class_fields reads what each declared class holds, once
    Given the parsed files of a repository and the language configuration
    When class_fields reduces every field of every declaration of every declared name to the facts that decide it
    Then it returns those facts per declared name, with every declaration of one name contributing its fields, and the parse tree is not read again after this
    But the walk happens here rather than inside the closure below, because walking it once per class per pass cost 21.8 seconds on prestodb/presto and recomputed the same field list every time the set grew

  Scenario: _field_fact reduces one field declaration to the three facts that decide it
    Given one field or property declaration and the language configuration
    When _field_fact reads whether the source fixes the reference, the bare type it names, and whether that type is an array
    Then it returns those three as data, so the decision needs no node and a test can state the rule without a parser
    But a declaration whose grammar recorded no type names the empty string, which is read as a type nobody read rather than as no type at all

  Scenario: changing_names closes the set of declared classes holding something that can change
    Given the facts for every declared class and the language's immutable types
    When changing_names repeats a pass over those facts until a pass adds no name
    Then a class holding a field the source leaves mutable goes in on the first pass, and a class whose fields are all fixed goes in when one of them names something already known to change
    And every holder above a mutable field ends in the set however long the chain, because each pass can only add names and the passes stop only when one adds nothing
    And it needs no depth limit and no visited set, since the names are finite and the set only grows
    But two classes holding each other end outside it, which is right, because neither holds anything that changes

  Scenario: _fact_can_change decides whether the thing one field reaches can change after construction
    Given one field's facts, the classes the repository declares, the ones already known to change, and the language's immutable types
    When _fact_can_change reads the three facts against those three sets
    Then a field the source leaves mutable, an array whatever it holds, a type the grammar never recorded, and a class already known to change all answer yes
    And a type on the language's immutable list answers no, and so does a class the tree declares that nothing has put in the changing set, which is how a chain of immutable holders stays immutable
    But a type the tree does not declare and the language does not settle answers yes, because the analyzer cannot open that class and a reference it cannot read is not a reference it has shown to be fixed

  Scenario: repo_classes names the two sets a field marked final is decided against
    Given the parsed files of a repository and the language configuration
    When repo_classes reads the fields once and closes the changing set over them
    Then it returns the declared names and the changing names together, settled before any file is scored
    But it is asked once per repository rather than once per file, because a field marked final is decided by reading the class its type names and that class is rarely in the same file

  Scenario: _reference_is_fixed asks whether the source fixes which thing a field names
    Given one field or property declaration and the language configuration
    When _reference_is_fixed reads the declared modifiers and, failing those, whether the declaration can be assigned after the object exists
    Then a field carrying final, readonly or const answers yes, and so does a C# property with no setter, which says the same thing in the other spelling the language offers
    But answering yes settles the reference and says nothing about what the reference reaches, which is why every caller asks about the declared type next

  Scenario: _declared_type_node finds the node carrying a declaration's type in either grammar
    Given one field or property declaration from Java or C#
    When _declared_type_node asks the declaration for its type and, failing that, asks each child for one
    Then it returns the node holding the declared type, reading the grammar that puts the type on the declaration and the grammar that puts it one level down on a variable declaration
    But a declaration whose grammar records no type at all comes back empty, and the caller then counts the field rather than clearing it

  Scenario: _bare_type_name reads a declared type's own name
    Given the node carrying a declared type
    When _bare_type_name drops the type arguments, the package and a trailing question mark
    Then a fully qualified generic reads as its short container name, because a list of immutable orders is still a list that accepts add and clear
    And dropping the package is what matches a qualified name against a class the repository declares under its short name
    But dropping the question mark is what stops a nullable primitive reading as state, since the grammar wraps a nullable in its own node and the text arrives one character off the immutable list

  Scenario: _is_settable asks whether a declaration can be assigned after the object exists
    Given a field or property declaration from a parsed class body
    When _is_settable looks for an accessor list and, inside it, a set accessor
    Then a declaration with no accessor list answers yes, which is every field in both languages and every construct in every other language that reaches here
    And a C# property answers yes only where it declares a setter, because a property with no setter cannot be reassigned and that is what readonly says about a field
    But an init-only property answers no, since it can be set while the object is being built and never again

  Scenario: _declared_names reads every name one declaration binds
    Given a field declaration with one or several declarators, or a C# property with none
    When _declared_names reads the declarators first and the declaration's own name field after
    Then a field yields one name per declarator, because a single declaration may bind several slots
    And a C# property yields the one name it carries in its own field, which is why reading only declarators counted no auto-property at all

  # A declaration with no initialiser is invisible: the line must contain an equals sign, so an uninitialised package-level variable never enters the set.
  Scenario: _module_mutables_c_scan reads C file-scope declarations from the parse tree
    Given a C translation unit holding file-scope declarations
    When _module_mutables_c_scan walks the root's children
    Then it returns the name each non-const declaration binds, whatever declarator form carries it
    And a function prototype contributes no name, while a function pointer does
    But a declaration carrying a const type qualifier is skipped whole, which is the same boundary the text heuristic drew

  Scenario: _c_declared_name unwraps a C declarator to the identifier it binds
    Given a declarator that may be an identifier, an initialiser, an array or a pointer form
    When _c_declared_name descends it
    Then it returns the identifier at the bottom
    But it returns None for a prototype reached through a wrapper, and None when no identifier is reachable

  Scenario: _module_mutables_text guesses the mutable bindings of the five text-scanned languages
    Given a parsed file in one of the text-scanned languages and that language's own immutability keywords
    When _module_mutables_text splits each candidate declaration's lines at the first equals sign and takes the last word before it
    Then it returns the names on lines that assign something and carry none of that language's immutability keywords
    And the keywords are read straight from the language with no shared default, which is what used to let one language's keyword immunise another's
    But a declaration written without an initialiser has no equals sign and is never seen at all, and an all-upper-case name is read as a constant whatever it holds

  # Candidates come from the shallow top-level walk only, so a function-local accumulator mutated by a nested closure never becomes a candidate.
  Scenario: _module_mutables_python_scan runs the Python rule over the top-level candidates
    Given a parsed Python file and its configuration
    When _module_mutables_python_scan collects the shallow candidates and applies the Python rule to them
    Then it returns the module-level names L1.18 treats as mutable state
    But it looks no deeper than a root child and one level below, so an accumulator declared inside a function and mutated by a closure beside it is never a candidate, contributes no name, and leaves that closure reading as though it touched no state at all

  Scenario: _module_mutables_specifier_scan runs the Rust rule over the top-level candidates
    Given a parsed Rust file and its configuration
    When _module_mutables_specifier_scan collects the shallow candidates and applies the mutability-keyword rule
    Then it returns the mutable statics of that file
    But it uses the same shallow candidate walk, so a mutable static declared inside a nested module block is out of its reach

  Scenario: shallow_candidates defines which declarations the module scan ever considers
    Given a parse-tree root and the declaration kinds that count as an assignment in this language
    When shallow_candidates reads the root's own children and one level below them
    Then it returns those declarations, the single wrapper level being what reaches a Python binding nested inside its own statement
    And the state enumeration imports the same list, so a declaration a rule read and declined can be told apart from one nobody walked
    But nothing inside a function, a class body or any deeper block is ever a candidate

  Scenario: _find_module_mutable_names dispatches to the scan its language declares
    Given a parsed file and its language configuration
    When _find_module_mutable_names looks up the scan that language names and runs it
    Then it returns that language's set of names L1.18 treats as external mutable state, with class fields standing in for module scope in Java and C#
    But a language whose configuration names no scan raises here, rather than falling through to a text heuristic nobody chose for it

  Scenario: _count_mutable_refs counts one function body's references to state it cannot bound
    Given a function body, the module-level mutable names, the names denoting the enclosing instance and the state the classifier managed to bound
    When _count_mutable_refs walks every node of the body against its four rules
    Then it returns how many references to unbounded outside state it saw, counting receiver-prefixed access, the instance and global variable node kinds, bare identifiers naming module state, and the raw text patterns
    And state the classifier bounded is subtracted, so a read keyed by a literal against a closed set no longer scores the same as an unbounded accumulator
    But one node can satisfy several rules and be charged several times, and the raw text patterns match any node whose text merely contains them, so a single such occurrence inside a body is charged once for every node enclosing it

  Scenario: _bounded_state_keys asks the classifier which state in this file has a countable reaching-set
    Given a parsed file, its repository-relative path, its language and the repository's immutable constructors
    When _bounded_state_keys runs the finite-testability classifier over the file and reads its findings
    Then it returns the keys whose verdict was neutral, which drive a decision, and whose partition was actually counted, all three conditions being required
    And state called neutral only because nothing branches on it is excluded, its partition being empty rather than finite
    But Go and C key their state by the record's own name while this walk sees the receiver or the pointer, so no Go or C reference is ever recognised as bounded and both keep their uncorrected, higher reading

  Scenario: _c_function_declarator finds the declarator a C function hangs its name and parameters off
    Given one C function definition node
    When _c_function_declarator walks the declarator chain past every pointer wrapper the return type puts in front of it
    Then it returns the function declarator, so the name reader and the parameter reader agree on which function they are reading
    But a definition whose chain reaches no function declarator returns nothing, and both readers then read nothing rather than guessing

  Scenario: _function_name reads the declared name of a function in any of the nine languages
    Given one function node
    When _function_name reads the name field, and falls back to the identifier at the end of a C declarator chain when there is none
    Then it returns the declared name, so the culprit listing names a C function as readily as a Python one
    But an anonymous function has no name to read and returns the empty string, which the culprit listing drops

  Scenario: _fixed_receivers returns the receiver keyword a language fixes for every function
    Given one function node and the configuration of a language that spells its receiver with a keyword
    When _fixed_receivers reads that keyword set off the configuration
    Then it returns self or this, the same set in every function of that language
    But the keyword is returned whether or not this function actually has a receiver, so a module-level function is read as though it could reach instance state

  Scenario: _go_method_receivers parses the receiver a Go method names for itself
    Given one Go function node and its language configuration
    When _go_method_receivers reads the identifiers out of the first parameter list, which is the receiver list
    Then it returns the receiver name, through which that method reaches its type's fields
    But a Go plain function is not a method declaration and gets an empty set, so nothing inside it can be read as instance access

  Scenario: _c_pointer_receivers treats a C function's pointer parameters as its receivers
    Given one C function definition node and its language configuration
    When _c_pointer_receivers reads the parameter list off the function declarator and keeps the identifier behind each pointer declarator
    Then it returns those names, so a struct field mutated through a pointer is counted as the reach into a caller's state that it is
    And a local pointer is never a receiver, because state a function allocates and fills for its own lifetime is not state it reached out of
    But a pointer to a caller's stack struct and a pointer to a process-wide singleton are one node type here, so C reads high on this axis rather than clean

  Scenario: _receiver_names dispatches to the receiver scan its language declares
    Given one function node and its language configuration
    When _receiver_names looks up the receiver scan that language names and runs it
    Then it returns the names denoting the state-holding record this function reaches into
    But a language whose configuration names no receiver scan raises here, rather than falling through to the empty set that made this whole arm dead code in C

  Scenario: _count_file_functions tallies one file's functions and its offenders
    Given a parsed file, the module mutable names and the bounded state
    When _count_file_functions walks the file for functions and counts the references inside each one's body
    Then it returns the total number of functions and how many of them touched unbounded outside state
    And no function is excluded from the denominator, the promised input and output boundary exclusion having been dropped rather than faked
    But a function whose body is not one of the recognised body node kinds is counted in the total and can never be counted as an offender

  Scenario: _parsed_roots reads and parses the production source once for every caller
    Given a repository, a language and its configuration
    When _parsed_roots reads every production file of that language and parses each one
    Then it returns the parse trees with their repository-relative paths, plus the number of files it could not read
    And one reader serves the ratio and both name listings, so the three cannot drift into scanning different file sets
    But test code, vendored code and everything else outside the production scope is never parsed here

  Scenario: _immutable_ctors_for gathers the constructors the classifier needs before it can resolve a constant
    Given a language and the already-parsed files of the repository
    When _immutable_ctors_for collects the repository's immutable constructors
    Then it returns them for Python and an empty set for every other language, which is what the classifier itself does
    And it takes the whole repository at once, because a constant built by a function defined in another file cannot be resolved from one file alone

  # With no function found anywhere, the ratio is zero and the band is Healthy: an empty denominator publishes the best score on the scale.
  Scenario: analyze_mutable_state publishes L1.18 over the whole repository
    Given a repository and a language
    When analyze_mutable_state parses the production source, finds each file's mutable names and bounded state, and counts the functions touching the rest
    Then it returns the percentage of functions referencing unbounded external mutable state, its band, and the two counts behind it
    And the figure is inflated by the whole input and output layer of every codebase it measures, because the boundary exclusion is gone and the canon row says so
    But a language with no configuration returns n/a, while a repository in which no function was found at all returns zero percent under the healthy band, over an empty denominator

  # The function's name is read from a name field, which a C function definition does not carry.
  Scenario: _file_mutable_names names the offending functions in one file
    Given a parsed file, the module mutable names and the bounded state
    When _file_mutable_names applies the same reference test as the count and keeps the names instead of a tally
    Then it returns the names of the functions in that file that touch unbounded outside state
    But it reads the name from the grammar's name field, and a C function definition binds its name through a declarator instead, so C reports a ratio with an empty list of culprits, and any function with no name field of its own, such as an anonymous arrow function, drops out the same way

  Scenario: mutable_function_names lists L1.18's culprits across the repository
    Given a repository and a language
    When mutable_function_names repeats the whole indicator walk and collects the names instead of the counts
    Then it returns the name of every function the indicator counts, in file order
    And it is additive and read-only, sharing the indicator's own reference test, so it can never move the value or the band
    But an unconfigured language returns an empty list, which reads exactly like a repository with no culprits

  Scenario: module_mutable_names lists the module bindings L1.18 calls mutable
    Given a repository and a language
    When module_mutable_names parses every production file and applies the module scan to each
    Then it returns the union of those names, a binding being a bound literal exactly when it is absent from the set
    But it discards the count of unreadable files rather than disclosing it, and an unconfigured language returns an empty set that reads exactly like a repository with no mutable bindings

  Scenario: text_of gives the source a node covers, and nothing when there is none
    Given a node, or nothing
    When text_of reads the node's text
    Then it returns that source decoded, replacing any byte it cannot read rather than raising
    And an absent node, or a node the parser produced with no text, returns the empty string
    But four sites read the text directly before this existed, and each of them raised on such a node, which no caller could have told from a node holding an empty string anyway
