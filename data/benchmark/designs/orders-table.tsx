// Benchmark: data table with search, filters, status badges and pagination (1280×800).
import { ChevronLeft, ChevronRight, Filter, Search } from "lucide-react";

const orders = [
  ["#3021", "Liam Carter", "Dec 2, 2026", "$129.00", "Paid"],
  ["#3020", "Sofia Rossi", "Dec 2, 2026", "$64.50", "Pending"],
  ["#3019", "Kenji Sato", "Dec 1, 2026", "$310.20", "Paid"],
  ["#3018", "Amara Okafor", "Nov 30, 2026", "$18.99", "Refunded"],
  ["#3017", "Noah Fischer", "Nov 30, 2026", "$842.00", "Paid"],
  ["#3016", "Chloé Martin", "Nov 29, 2026", "$57.25", "Failed"],
  ["#3015", "Diego Alvarez", "Nov 29, 2026", "$99.00", "Pending"],
  ["#3014", "Priya Nair", "Nov 28, 2026", "$145.80", "Paid"],
];

const badge: Record<string, string> = {
  Paid: "bg-green-100 text-green-800",
  Pending: "bg-yellow-100 text-yellow-800",
  Refunded: "bg-gray-100 text-gray-700",
  Failed: "bg-red-100 text-red-800",
};

export default function App() {
  return (
    <div className="h-[800px] w-[1280px] bg-white px-12 py-10 font-sans text-gray-900">
      <div className="flex items-end justify-between">
        <div>
          <h1 className="text-2xl font-bold">Orders</h1>
          <p className="mt-1 text-sm text-gray-500">1,284 orders in the last 30 days</p>
        </div>
        <button className="rounded-lg bg-violet-600 px-4 py-2 text-sm font-semibold text-white">Create order</button>
      </div>
      <div className="mt-6 flex gap-3">
        <div className="flex h-10 w-80 items-center gap-2 rounded-lg border border-gray-300 px-3 text-sm text-gray-400">
          <Search className="size-4" /> Search orders
        </div>
        <button className="flex h-10 items-center gap-2 rounded-lg border border-gray-300 px-3 text-sm font-medium text-gray-700">
          <Filter className="size-4" /> Status: All
        </button>
      </div>
      <table className="mt-6 w-full text-left text-sm">
        <thead className="border-b border-gray-200 text-xs uppercase tracking-wide text-gray-500">
          <tr>
            {["Order", "Customer", "Date", "Total", "Status"].map((h) => (
              <th key={h} className="py-3 font-semibold">{h}</th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-100">
          {orders.map(([id, name, date, total, status]) => (
            <tr key={id}>
              <td className="py-3.5 font-medium text-violet-700">{id}</td>
              <td className="py-3.5">{name}</td>
              <td className="py-3.5 text-gray-500">{date}</td>
              <td className="py-3.5 font-medium">{total}</td>
              <td className="py-3.5">
                <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${badge[status]}`}>{status}</span>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-6 flex items-center justify-between text-sm text-gray-500">
        <span>Showing 1–8 of 1,284</span>
        <div className="flex gap-2">
          <button className="flex size-9 items-center justify-center rounded-lg border border-gray-300"><ChevronLeft className="size-4" /></button>
          <button className="flex size-9 items-center justify-center rounded-lg bg-violet-600 font-medium text-white">1</button>
          <button className="flex size-9 items-center justify-center rounded-lg border border-gray-300">2</button>
          <button className="flex size-9 items-center justify-center rounded-lg border border-gray-300">3</button>
          <button className="flex size-9 items-center justify-center rounded-lg border border-gray-300"><ChevronRight className="size-4" /></button>
        </div>
      </div>
    </div>
  );
}
