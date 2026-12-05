// Benchmark: split-screen sign-in form (1280×800).
export default function App() {
  return (
    <div className="flex h-[800px] w-[1280px] font-sans">
      <div className="flex w-1/2 flex-col justify-between bg-emerald-800 p-14 text-emerald-50">
        <span className="text-2xl font-bold">Harvest&amp;Co</span>
        <div>
          <p className="text-3xl font-medium leading-snug">
            “We cut our month-end close from nine days to three.”
          </p>
          <p className="mt-6 text-sm text-emerald-200">Dana Whitfield · CFO, Larkspur Farms</p>
        </div>
        <p className="text-xs text-emerald-300">© 2026 Harvest&amp;Co Accounting</p>
      </div>

      <div className="flex w-1/2 items-center justify-center bg-white">
        <form className="w-[380px]">
          <h1 className="text-2xl font-semibold text-gray-900">Welcome back</h1>
          <p className="mt-1 text-sm text-gray-500">Sign in to your account to continue.</p>

          <button type="button" className="mt-8 flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-gray-300 text-sm font-medium text-gray-700">
            <span className="size-4 rounded-full bg-gradient-to-br from-red-500 via-yellow-400 to-blue-500" />
            Continue with Google
          </button>

          <div className="my-6 flex items-center gap-3 text-xs text-gray-400">
            <div className="h-px flex-1 bg-gray-200" /> or <div className="h-px flex-1 bg-gray-200" />
          </div>

          <label className="block text-sm font-medium text-gray-700">Email</label>
          <input className="mt-1.5 h-11 w-full rounded-lg border border-gray-300 px-3 text-sm" defaultValue="dana@larkspur.farm" />
          <div className="mt-4 flex justify-between text-sm">
            <label className="font-medium text-gray-700">Password</label>
            <span className="font-medium text-emerald-700">Forgot password?</span>
          </div>
          <input type="password" className="mt-1.5 h-11 w-full rounded-lg border border-gray-300 px-3 text-sm" defaultValue="hunter22" />

          <label className="mt-4 flex items-center gap-2 text-sm text-gray-600">
            <input type="checkbox" defaultChecked className="size-4 accent-emerald-700" /> Keep me signed in
          </label>

          <button type="button" className="mt-6 h-11 w-full rounded-lg bg-emerald-700 text-sm font-semibold text-white">Sign in</button>
          <p className="mt-6 text-center text-sm text-gray-500">
            New here? <span className="font-medium text-emerald-700">Create an account</span>
          </p>
        </form>
      </div>
    </div>
  );
}
