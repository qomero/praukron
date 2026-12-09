- The embedded graph resolves TypeScript and JavaScript imports written through
  a path alias, such as `from "@/lib/auth"`. It reads `compilerOptions.paths`
  and `baseUrl` from the nearest `tsconfig.json` or `jsconfig.json` above each
  file, follows `extends` by relative path, and accepts comments and trailing
  commas. A call through such an import now gets the same edge as a call
  through a relative import, so `engine query callers` finds it. A project
  without such a file is indexed as before.
