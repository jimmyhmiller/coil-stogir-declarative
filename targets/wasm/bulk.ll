declare void @llvm.memcpy.p0.p0.i64(ptr, ptr, i64, i1)

declare void @llvm.memmove.p0.p0.i64(ptr, ptr, i64, i1)

declare void @llvm.memset.p0.i64(ptr, i8, i64, i1)

define weak hidden ptr @memcpy(ptr %d, ptr %s, i64 %n) {
  call void @llvm.memcpy.p0.p0.i64(ptr %d, ptr %s, i64 %n, i1 false)
  ret ptr %d
}

define weak hidden ptr @memmove(ptr %d, ptr %s, i64 %n) {
  call void @llvm.memmove.p0.p0.i64(ptr %d, ptr %s, i64 %n, i1 false)
  ret ptr %d
}

define weak hidden ptr @memset(ptr %d, i32 %c, i64 %n) {
  %byte = trunc i32 %c to i8
  call void @llvm.memset.p0.i64(ptr %d, i8 %byte, i64 %n, i1 false)
  ret ptr %d
}
