type Props = { title: string; module: string; what: string }

export function ComingSoon({ title, module, what }: Props) {
  return (
    <div className="max-w-2xl">
      <h1 className="text-2xl font-semibold">{title}</h1>
      <div className="mt-6 rounded-xl border border-dashed border-slate-300 bg-white p-8 text-slate-600">
        <div className="text-sm font-medium uppercase tracking-wide text-blue-800">Unlocks with {module}</div>
        <p className="mt-2">{what}</p>
      </div>
    </div>
  )
}
