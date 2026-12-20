define weak ptr @memcpy(ptr %d, ptr %s, i64 %n) "no-builtins" {
entry:
  br label %loop
loop:
  %i = phi i64 [0, %entry], [%next, %body]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %exit, label %body
body:
  %from = getelementptr i8, ptr %s, i64 %i
  %byte = load i8, ptr %from
  %to = getelementptr i8, ptr %d, i64 %i
  store i8 %byte, ptr %to
  %next = add i64 %i, 1
  br label %loop
exit:
  ret ptr %d
}

define weak ptr @memmove(ptr %d, ptr %s, i64 %n) "no-builtins" {
entry:
  %dst = ptrtoint ptr %d to i64
  %src = ptrtoint ptr %s to i64
  %forward = icmp ule i64 %dst, %src
  br i1 %forward, label %up, label %down
up:
  %i = phi i64 [0, %entry], [%next, %up.body]
  %up.done = icmp eq i64 %i, %n
  br i1 %up.done, label %exit, label %up.body
up.body:
  %up.from = getelementptr i8, ptr %s, i64 %i
  %up.byte = load i8, ptr %up.from
  %up.to = getelementptr i8, ptr %d, i64 %i
  store i8 %up.byte, ptr %up.to
  %next = add i64 %i, 1
  br label %up
down:
  %j = phi i64 [%n, %entry], [%prev, %down.body]
  %down.done = icmp eq i64 %j, 0
  br i1 %down.done, label %exit, label %down.body
down.body:
  %prev = sub i64 %j, 1
  %down.from = getelementptr i8, ptr %s, i64 %prev
  %down.byte = load i8, ptr %down.from
  %down.to = getelementptr i8, ptr %d, i64 %prev
  store i8 %down.byte, ptr %down.to
  br label %down
exit:
  ret ptr %d
}

define weak ptr @memset(ptr %d, i32 %c, i64 %n) "no-builtins" {
entry:
  %byte = trunc i32 %c to i8
  br label %loop
loop:
  %i = phi i64 [0, %entry], [%next, %body]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %exit, label %body
body:
  %to = getelementptr i8, ptr %d, i64 %i
  store i8 %byte, ptr %to
  %next = add i64 %i, 1
  br label %loop
exit:
  ret ptr %d
}

define weak i32 @memcmp(ptr %x, ptr %y, i64 %n) "no-builtins" {
entry:
  br label %loop
loop:
  %i = phi i64 [0, %entry], [%next, %same]
  %done = icmp eq i64 %i, %n
  br i1 %done, label %equal, label %body
body:
  %xp = getelementptr i8, ptr %x, i64 %i
  %yp = getelementptr i8, ptr %y, i64 %i
  %xb = load i8, ptr %xp
  %yb = load i8, ptr %yp
  %eq = icmp eq i8 %xb, %yb
  br i1 %eq, label %same, label %differ
same:
  %next = add i64 %i, 1
  br label %loop
differ:
  %xw = zext i8 %xb to i32
  %yw = zext i8 %yb to i32
  %diff = sub i32 %xw, %yw
  ret i32 %diff
equal:
  ret i32 0
}
