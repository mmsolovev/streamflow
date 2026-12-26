export function TelegramMessageMock({
  label,
  status,
  imageUrl,
  html,
  fallback,
}: {
  label: string
  status: string
  imageUrl: string | null
  html: string
  fallback: string
}) {
  return (
    <div className="mx-auto w-full max-w-md overflow-hidden rounded-lg border border-white/10 bg-[#17212b] shadow-lg shadow-black/20">
      <div className="flex items-center justify-between gap-2 border-b border-white/10 px-3 py-2 text-xs">
        <span className="font-medium text-white">{label}</span>
        <span className="text-white/55">{status}</span>
      </div>
      {imageUrl ? <img src={imageUrl} alt="" className="block h-auto w-full object-contain" /> : null}
      <div className="min-h-20 whitespace-pre-wrap break-words px-3 py-3 text-[15px] leading-relaxed text-white [&_a]:text-[#6ab3f3] [&_a]:underline">
        {html ? <div dangerouslySetInnerHTML={{ __html: html }} /> : fallback}
      </div>
    </div>
  )
}
