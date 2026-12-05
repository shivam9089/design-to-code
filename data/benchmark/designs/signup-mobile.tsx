// Benchmark: mobile sign-up form with a step indicator (390×844).
export default function App() {
  return (
    <div className="flex h-[844px] w-[390px] flex-col bg-white px-6 pt-16 font-sans text-gray-900">
      <div className="flex gap-2">
        <span className="h-1.5 flex-1 rounded-full bg-pink-500" />
        <span className="h-1.5 flex-1 rounded-full bg-pink-500" />
        <span className="h-1.5 flex-1 rounded-full bg-gray-200" />
      </div>
      <p className="mt-6 text-sm font-medium text-pink-600">Step 2 of 3</p>
      <h1 className="mt-2 text-3xl font-bold leading-tight">Create your account</h1>
      <p className="mt-2 text-gray-500">It takes less than a minute.</p>

      <div className="mt-8 space-y-5">
        {[
          ["Full name", "Lena Hoffmann"],
          ["Email", "lena@hoffmann.de"],
          ["Password", "••••••••••"],
        ].map(([label, value]) => (
          <label key={label} className="block">
            <span className="text-sm font-semibold">{label}</span>
            <div className="mt-2 h-12 rounded-xl border-2 border-gray-200 px-4 leading-[44px] text-gray-700">{value}</div>
          </label>
        ))}
        <p className="text-xs text-gray-500">At least 8 characters, with a number and a symbol.</p>
      </div>

      <label className="mt-6 flex gap-3 text-sm text-gray-600">
        <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-md bg-pink-500 text-xs text-white">✓</span>
        I agree to the Terms of Service and the Privacy Policy.
      </label>

      <div className="mt-auto pb-10">
        <button className="h-14 w-full rounded-2xl bg-pink-500 text-lg font-semibold text-white">Continue</button>
        <p className="mt-4 text-center text-sm text-gray-500">
          Already have an account? <span className="font-semibold text-pink-600">Log in</span>
        </p>
      </div>
    </div>
  );
}
