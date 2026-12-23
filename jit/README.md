# Support for just-in-time compilers

What a runtime needs of a compiler besides code: to find what a function is in the
middle of. Nothing here knows a language, an object or a collector. The clients are
language runtimes in the same process, and compilers that put code into somebody else's.

## Maps

A runtime has control during some calls: an allocation, a poll, a call of a function that
may allocate. A collector that moves objects then has to find every reference in the
frame, and change it. [`native/cir-maps.pass`](../native/cir-maps.pass) sees to it for any
CIR function, whatever compiles it afterwards.

```clojure
(cir/finish! f)
(let [m (code/mapping! maker f level)]
  (cir-maps/track! m object REFERENCE)   ; each value the runtime has to find, and its kind
  (cir-maps/site! m call)                ; each call the runtime may have control in
  (code/make! maker f level))            ; compiled, loaded, with its maps
```

- **Tracked values.** A kind is any number of the client's: a reference, one in 32 bits, a
  tagged word. At each mapped call every tracked value that is wanted afterwards is in the
  frame, and is read from there again after it. A value that something else is computed
  from is not kept back: the address of an element has to be computed again after a call,
  and `check!` finds a function that does not.
- **What it costs.** A value wanted over a call in ordinary code is stored once, where it
  is made. One wanted only over calls in cold blocks (a poll that seldom has to stop, a way
  out of optimized code) is stored in those, and costs the rest of the function nothing.
- **Shown values.** An argument with `cir::AF-SHOWN` is not passed: the map says where it
  is while the call runs, or which constant it is. That is how a function says what it was
  doing, in its own language's terms.

[`maps.coil`](maps.coil) is the table a runtime reads: for each place a call returns to,
where the tracked values are and what is shown, by how far each is from the frame register.
It holds no address. [`code.coil`](code.coil) compiles and loads functions with their
maps, finds which one an address is in, walks frames, and makes doors: functions that call
the runtime with the address of a frame.

## Frames

[`stack.coil`](stack.coil) walks the frames of compiled code on a thread's stack, from the
innermost out, past frames of the runtime that it says it put between them. With what each
call says of the functions it is in ([`states.coil`](states.coil)) that is a stack trace, of
functions put in place of calls too.

## Leaving and entering code in the middle

A call that shows values can say what a function was doing, in its language's terms:
which function, where in it, what was in its variables, and the same of each function put
in place of a call ([`states.coil`](states.coil)). The runtime reads that from the frame
and goes on elsewhere. The same words in an array are how code of the function is
entered at that place. Neither code knows how the other keeps anything.

## Tiers

[`tier.coil`](tier.coil) decides which code a function runs, for any language:

- First code is made at once and counts down as it is used, at its start and where loops
  begin. Below zero it asks (`used!`), and better code is made, on a thread of its own or
  while it waits. A loop goes on in better code from where it is.
- Better code that sees what it did not expect calls `leave!`. Each of the functions in
  its frame goes on in first code from where it was, the innermost first, and its result
  goes to the next one out. First code for a place in the middle is made when it is
  first wanted there. Code that is left too often is given up; the next is made later.
- What better code takes for granted is said by numbers of the client's (`assume!`).
  When one stops holding (`broken!`), no code that assumed it is entered again, and code
  that is running asks after each call that may have changed it.
- Code that was given up is let go once no frame is in it: a collector that walks the
  frames says which code it saw (`seen!`, `release!`).

[`rounds.coil`](rounds.coil) is for loops of a client that stops threads at polls. A loop
polls once in a budget of rounds, so that in between nothing it holds can move or change.
[`loops.coil`](loops.coil) finds the loops of the client's own blocks for that. Where the
function can be left before a loop (`enter-or-leave!`), `native/cir-rounds.pass` makes the
loop's own tests there, once: that a reference is not null, that an index is in bounds from
the first round to the last. If one fails, the function is left before the loop, which may be
for a round that would never have come; the client notices when that happens and compiles
without. A word that stays the same is read there too, but only if the first round comes to it
or, where the client promises as much, if its address is not zero. The count of rounds goes too, into the loop's own limit, so that what is left is a
loop with one test, of which several rounds can be done at once.

The client compiles. It builds the CIR and says what is mapped and shown. Its language,
its objects and its guesses stay its own.

## Tests

[`tests/maps.coil`](../tests/maps.coil) runs random programs with a collector that moves
every object at every such call, at both levels, against the interpreter.
`stogir-lox` (a project of its own, beside this one) is a whole language on this: Lox, its interpreter
taken out, with both tiers, functions put in place of calls, and clox's own collector, which finds what
frames hold by the maps. Its `src/jit.coil` is the place to begin for a language of one's own.

[`tests/dynamic.coil`](../tests/dynamic.coil) is a small dynamic language in about a
thousand lines: objects that get fields as it runs, integers that become floats,
functions replaced while they run, inline caches, functions put in place of calls, and
a moving collector. It runs random programs both interpreted and through the tiers, and
they must agree.
[`tests/rounds.coil`](../tests/rounds.coil) runs random loops with budgets and early tests
against the same ones with neither, over arrays too short or missing and counters that reach
the ends of a word, and sees that every loop comes to its polls.
