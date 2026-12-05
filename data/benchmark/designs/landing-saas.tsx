// Benchmark: SaaS landing page hero (1280×800).
import { ArrowRight, BarChart3, Lock, Zap } from "lucide-react";

const features = [
  { icon: Zap, title: "Instant sync", body: "Changes reach every device in under 100 ms." },
  { icon: Lock, title: "Private by default", body: "End-to-end encryption on every plan." },
  { icon: BarChart3, title: "Usage insights", body: "See where your team spends its time." },
];

export default function App() {
  return (
    <div className="h-[800px] w-[1280px] bg-white font-sans text-gray-900">
      <nav className="flex items-center justify-between px-20 py-6">
        <span className="text-xl font-extrabold tracking-tight">
          flow<span className="text-orange-500">ly</span>
        </span>
        <div className="flex gap-10 text-sm font-medium text-gray-600">
          <span>Features</span>
          <span>Customers</span>
          <span>Pricing</span>
          <span>Changelog</span>
        </div>
        <div className="flex items-center gap-4 text-sm font-medium">
          <span className="text-gray-600">Log in</span>
          <button className="rounded-md bg-gray-900 px-4 py-2 text-white">Get started</button>
        </div>
      </nav>

      <section className="mx-auto mt-16 max-w-3xl text-center">
        <span className="inline-flex items-center gap-2 rounded-full bg-orange-50 px-3 py-1 text-xs font-semibold text-orange-700">
          New · Offline mode is here
        </span>
        <h1 className="mt-6 text-6xl font-extrabold leading-[1.05] tracking-tight">
          Plan less. <span className="text-orange-500">Ship more.</span>
        </h1>
        <p className="mx-auto mt-6 max-w-xl text-lg text-gray-500">
          Flowly turns scattered tasks into one calm timeline your whole team can trust.
        </p>
        <div className="mt-8 flex justify-center gap-3">
          <button className="flex items-center gap-2 rounded-md bg-orange-500 px-6 py-3 font-semibold text-white">
            Start free trial <ArrowRight className="size-4" />
          </button>
          <button className="rounded-md border border-gray-300 px-6 py-3 font-semibold text-gray-700">Book a demo</button>
        </div>
      </section>

      <div className="mt-20 grid grid-cols-3 gap-8 px-28">
        {features.map((f) => (
          <div key={f.title} className="rounded-xl border border-gray-200 p-6">
            <div className="flex size-10 items-center justify-center rounded-lg bg-orange-100 text-orange-600">
              <f.icon className="size-5" />
            </div>
            <h3 className="mt-4 font-semibold">{f.title}</h3>
            <p className="mt-1 text-sm text-gray-500">{f.body}</p>
          </div>
        ))}
      </div>
    </div>
  );
}
