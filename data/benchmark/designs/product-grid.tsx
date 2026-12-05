// Benchmark: e-commerce product grid with filters (1280×800).
import { Heart, ShoppingBag, Star } from "lucide-react";

const products = [
  { name: "Linen overshirt", price: "$89", color: "from-stone-200 to-stone-400", rating: 4.8, tag: "New" },
  { name: "Merino crew sweater", price: "$120", color: "from-sky-200 to-sky-400", rating: 4.6, tag: null },
  { name: "Canvas tote", price: "$38", color: "from-amber-100 to-amber-300", rating: 4.9, tag: "Bestseller" },
  { name: "Wool beanie", price: "$29", color: "from-rose-200 to-rose-400", rating: 4.5, tag: null },
  { name: "Selvedge jeans", price: "$145", color: "from-indigo-300 to-indigo-500", rating: 4.7, tag: null },
  { name: "Leather belt", price: "$54", color: "from-orange-200 to-orange-400", rating: 4.4, tag: "−20%" },
  { name: "Cotton tee, 3-pack", price: "$48", color: "from-gray-100 to-gray-300", rating: 4.8, tag: null },
  { name: "Rain shell", price: "$168", color: "from-teal-200 to-teal-400", rating: 4.6, tag: "New" },
];

export default function App() {
  return (
    <div className="h-[800px] w-[1280px] overflow-hidden bg-white font-sans text-neutral-900">
      <header className="flex items-center justify-between px-12 py-5">
        <span className="text-lg font-black uppercase tracking-widest">Oaken</span>
        <div className="flex gap-8 text-sm"><span>Women</span><span className="font-semibold underline underline-offset-8">Men</span><span>Home</span><span>Sale</span></div>
        <ShoppingBag className="size-5" />
      </header>
      <div className="flex items-center justify-between px-12 pt-4">
        <h1 className="text-3xl font-semibold">Men's essentials</h1>
        <div className="flex gap-2 text-sm">
          {["All", "Tops", "Bottoms", "Accessories"].map((f, i) => (
            <span key={f} className={`rounded-full border px-4 py-1.5 ${i === 0 ? "border-neutral-900 bg-neutral-900 text-white" : "border-neutral-300"}`}>{f}</span>
          ))}
        </div>
      </div>
      <div className="grid grid-cols-4 gap-x-6 gap-y-8 px-12 pt-8">
        {products.map((p) => (
          <div key={p.name}>
            <div className={`relative h-56 rounded-lg bg-gradient-to-br ${p.color}`}>
              {p.tag && <span className="absolute left-3 top-3 rounded bg-white px-2 py-0.5 text-xs font-semibold">{p.tag}</span>}
              <Heart className="absolute right-3 top-3 size-5 text-white" />
            </div>
            <div className="mt-3 flex items-start justify-between">
              <div>
                <p className="text-sm font-medium">{p.name}</p>
                <p className="mt-1 flex items-center gap-1 text-xs text-neutral-500">
                  <Star className="size-3 fill-amber-400 text-amber-400" /> {p.rating}
                </p>
              </div>
              <p className="text-sm font-semibold">{p.price}</p>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
