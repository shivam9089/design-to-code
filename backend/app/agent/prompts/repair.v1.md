The React component below fails to ${failure}. Fix it.

Errors:
<errors>
${errors}
</errors>

Current `App.tsx`:
```tsx
${code}
```

Return search/replace edits that fix the errors with the smallest possible change:
- `find`: an exact snippet copied from the current file, long enough to match only one place.
- `replace`: the corrected text.
- `reason`: the error it fixes.

Allowed imports are only "react" and "react-dom". Don't change the design.
