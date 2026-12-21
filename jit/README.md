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

[`tests/maps.coil`](../tests/maps.coil) runs random programs with a collector that moves
every object at every such call, at both levels, against the interpreter.
