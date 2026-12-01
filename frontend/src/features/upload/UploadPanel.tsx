import { useEffect, useRef, useState, type DragEvent } from 'react'

const ACCEPTED = ['image/png', 'image/jpeg', 'image/webp']
const MAX_BYTES = 10 * 1024 * 1024

type Props = {
  busy: boolean
  onSubmit: (file: File, viewportWidth?: number) => void
}

export function UploadPanel({ busy, onSubmit }: Props) {
  const [file, setFile] = useState<File | null>(null)
  const [previewUrl, setPreviewUrl] = useState<string | null>(null)
  const [width, setWidth] = useState('')
  const [dragging, setDragging] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const urlRef = useRef<string | null>(null)

  // Release the object URL when the panel unmounts.
  useEffect(() => () => {
    if (urlRef.current) URL.revokeObjectURL(urlRef.current)
  }, [])

  const choose = (candidate: File | undefined) => {
    if (!candidate) return
    if (!ACCEPTED.includes(candidate.type)) return setProblem('Use a PNG, JPEG or WebP image.')
    if (candidate.size > MAX_BYTES) return setProblem('The image must be 10 MB or smaller.')
    if (urlRef.current) URL.revokeObjectURL(urlRef.current)
    urlRef.current = URL.createObjectURL(candidate)
    setPreviewUrl(urlRef.current)
    setProblem(null)
    setFile(candidate)
  }

  const onDrop = (e: DragEvent) => {
    e.preventDefault()
    setDragging(false)
    choose(e.dataTransfer.files[0])
  }

  const parsedWidth = width ? Number(width) : undefined
  const widthInvalid = parsedWidth !== undefined && (parsedWidth < 320 || parsedWidth > 1920)

  return (
    <section className="space-y-4">
      <button
        type="button"
        onClick={() => inputRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault()
          setDragging(true)
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`flex w-full flex-col items-center justify-center rounded-xl border-2 border-dashed p-4 text-center transition ${
          dragging ? 'border-indigo-500 bg-indigo-50' : 'border-slate-300 hover:border-slate-400'
        }`}
      >
        {previewUrl ? (
          <img src={previewUrl} alt="Selected screenshot" className="max-h-48 rounded-md object-contain" />
        ) : (
          <span className="py-8 text-sm text-slate-500">
            <span className="font-medium text-slate-700">Drop a UI screenshot</span> or click to choose
            <br />
            PNG, JPEG or WebP · up to 10 MB
          </span>
        )}
      </button>
      <input
        ref={inputRef}
        type="file"
        accept={ACCEPTED.join(',')}
        className="hidden"
        data-testid="file-input"
        onChange={(e) => choose(e.target.files?.[0])}
      />
      {file && <p className="truncate text-xs text-slate-500">{file.name}</p>}
      {problem && <p className="text-sm text-rose-600">{problem}</p>}

      <label className="block text-sm">
        <span className="text-slate-600">Viewport width (px)</span>
        <input
          type="number"
          min={320}
          max={1920}
          placeholder="auto"
          value={width}
          onChange={(e) => setWidth(e.target.value)}
          className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm"
        />
        <span className="mt-1 block text-xs text-slate-400">
          Leave empty to infer it from the image (2× captures are detected).
        </span>
      </label>

      <button
        type="button"
        disabled={!file || busy || widthInvalid}
        onClick={() => file && onSubmit(file, parsedWidth)}
        className="w-full rounded-lg bg-indigo-600 px-4 py-2.5 font-medium text-white transition hover:bg-indigo-500 disabled:cursor-not-allowed disabled:bg-slate-300"
      >
        {busy ? 'Generating…' : 'Generate code'}
      </button>
    </section>
  )
}
