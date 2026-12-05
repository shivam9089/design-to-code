// Benchmark: 404 page with large type and a search box (1280×800).
import { Search } from "lucide-react";

export default function App() {
  return (
    <div className="flex h-[800px] w-[1280px] flex-col items-center justify-center bg-gradient-to-b from-sky-50 to-white font-sans text-slate-900">
      <p className="text-[160px] font-black leading-none tracking-tighter text-sky-200">404</p>
      <h1 className="-mt-6 text-4xl font-bold">This page drifted off</h1>
      <p className="mt-4 max-w-md text-center text-slate-500">
        The link may be broken, or the page may have moved. Try searching the help center instead.
      </p>
      <div className="mt-8 flex h-12 w-[440px] items-center gap-3 rounded-full border border-slate-300 bg-white px-5 text-slate-400 shadow-sm">
        <Search className="size-5" /> Search help articles
      </div>
      <div className="mt-8 flex gap-4 text-sm font-semibold">
        <button className="rounded-full bg-sky-600 px-6 py-3 text-white">Back to home</button>
        <button className="rounded-full px-6 py-3 text-sky-700">Contact support</button>
      </div>
    </div>
  );
}
