// Benchmark: settings page with side navigation, form fields and toggles (1280×800).
function Toggle({ on }: { on: boolean }) {
  return (
    <span className={`flex h-6 w-11 items-center rounded-full p-0.5 ${on ? "bg-blue-600" : "bg-gray-300"}`}>
      <span className={`size-5 rounded-full bg-white shadow ${on ? "translate-x-5" : ""}`} />
    </span>
  );
}

export default function App() {
  const nav = ["Profile", "Account", "Notifications", "Billing", "Integrations"];
  return (
    <div className="h-[800px] w-[1280px] bg-gray-50 font-sans text-gray-900">
      <header className="border-b border-gray-200 bg-white px-12 py-5">
        <h1 className="text-xl font-semibold">Settings</h1>
      </header>
      <div className="flex gap-12 px-12 py-10">
        <nav className="w-52 space-y-1 text-sm">
          {nav.map((n, i) => (
            <div key={n} className={`rounded-md px-3 py-2 ${i === 0 ? "bg-white font-medium text-blue-700 shadow-sm" : "text-gray-600"}`}>
              {n}
            </div>
          ))}
        </nav>
        <div className="flex-1 space-y-6">
          <section className="rounded-lg border border-gray-200 bg-white p-6">
            <h2 className="font-semibold">Public profile</h2>
            <p className="text-sm text-gray-500">This information is shown to your teammates.</p>
            <div className="mt-6 flex items-center gap-4">
              <div className="flex size-16 items-center justify-center rounded-full bg-blue-100 text-xl font-semibold text-blue-700">MR</div>
              <button className="rounded-md border border-gray-300 px-3 py-1.5 text-sm font-medium">Change photo</button>
              <span className="text-sm text-gray-500">JPG or PNG, max 2 MB</span>
            </div>
            <div className="mt-6 grid grid-cols-2 gap-5">
              {[
                ["First name", "Maya"],
                ["Last name", "Ruiz"],
                ["Job title", "Product designer"],
                ["Location", "Lisbon, Portugal"],
              ].map(([label, value]) => (
                <label key={label} className="text-sm font-medium text-gray-700">
                  {label}
                  <input className="mt-1.5 block h-10 w-full rounded-md border border-gray-300 px-3 font-normal" defaultValue={value} />
                </label>
              ))}
            </div>
          </section>
          <section className="rounded-lg border border-gray-200 bg-white p-6">
            <h2 className="font-semibold">Email notifications</h2>
            {[
              ["Comments", "When someone replies to your comment", true],
              ["Mentions", "When someone mentions you", true],
              ["Weekly digest", "A summary of activity every Monday", false],
            ].map(([title, body, on]) => (
              <div key={title as string} className="flex items-center justify-between border-t border-gray-100 py-4 first:border-0">
                <div>
                  <p className="text-sm font-medium">{title as string}</p>
                  <p className="text-sm text-gray-500">{body as string}</p>
                </div>
                <Toggle on={on as boolean} />
              </div>
            ))}
          </section>
          <div className="flex justify-end gap-3">
            <button className="rounded-md px-4 py-2 text-sm font-medium text-gray-700">Cancel</button>
            <button className="rounded-md bg-blue-600 px-4 py-2 text-sm font-semibold text-white">Save changes</button>
          </div>
        </div>
      </div>
    </div>
  );
}
