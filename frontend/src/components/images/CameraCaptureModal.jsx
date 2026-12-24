import { useCallback, useEffect, useRef, useState } from 'react'
import { AlertCircle, Camera, SwitchCamera, X } from 'lucide-react'

export function CameraCaptureModal({ onCapture, onClose }) {
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const [facingMode, setFacingMode] = useState('environment')
  const [error, setError] = useState(null)
  const [starting, setStarting] = useState(true)

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop())
      streamRef.current = null
    }
  }, [])

  const startCamera = useCallback(async (mode) => {
    stopStream()
    setStarting(true)
    setError(null)

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setError('Camera access is not supported in this browser or context. Please upload an image file instead.')
      setStarting(false)
      return
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: mode },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      })
      streamRef.current = stream
      if (videoRef.current) {
        videoRef.current.srcObject = stream
        await videoRef.current.play()
      }
    } catch (err) {
      const msg =
        err.name === 'NotAllowedError'
          ? 'Camera permission was denied. Allow camera access in your browser settings or upload an image file.'
          : err.name === 'NotFoundError'
            ? 'No camera device was detected. Please use the file upload option.'
            : 'Unable to start the device camera. Please use the file upload option.'
      setError(msg)
    } finally {
      setStarting(false)
    }
  }, [stopStream])

  useEffect(() => {
    startCamera(facingMode)
    return () => stopStream()
  }, [facingMode, startCamera, stopStream])

  const handleCapture = () => {
    const video = videoRef.current
    if (!video || !video.videoWidth || !video.videoHeight) return

    const canvas = document.createElement('canvas')
    canvas.width = video.videoWidth
    canvas.height = video.videoHeight
    const ctx = canvas.getContext('2d')
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height)

    const trackSettings = streamRef.current?.getVideoTracks?.()[0]?.getLabel?.() || 'Browser Camera'
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          setError('Failed to capture frame from camera.')
          return
        }
        const file = new File([blob], `camera-capture-${Date.now()}.png`, { type: 'image/png' })
        stopStream()
        onCapture({
          file,
          width: canvas.width,
          height: canvas.height,
          deviceInfo: trackSettings,
          capturedAt: new Date().toISOString(),
          source: 'camera',
        })
      },
      'image/png',
    )
  }

  return (
    <div
      className="fixed inset-0 z-50 bg-navy-950/75 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Capture Urine Strip Image"
    >
      <div className="bg-white border border-lab-border rounded-lg shadow-xl max-w-2xl w-full overflow-hidden">
        <div className="px-5 py-3.5 border-b border-lab-border flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Camera className="w-4 h-4 text-teal-600" />
            <h3 className="text-sm font-semibold text-navy-900">Device Camera Capture</h3>
          </div>
          <button
            type="button"
            onClick={() => {
              stopStream()
              onClose()
            }}
            className="p-1 rounded text-slate-400 hover:text-navy-900 hover:bg-slate-100"
            aria-label="Close camera"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="bg-navy-950 relative aspect-video flex items-center justify-center">
          {error ? (
            <div className="p-6 text-center max-w-md space-y-2">
              <AlertCircle className="w-8 h-8 text-amber-400 mx-auto" />
              <p className="text-sm text-white font-medium">Camera Unavailable</p>
              <p className="text-xs text-slate-300 leading-relaxed">{error}</p>
            </div>
          ) : (
            <>
              <video
                ref={videoRef}
                playsInline
                muted
                className="w-full h-full object-contain"
              />
              {starting && (
                <div className="absolute inset-0 bg-navy-950/70 flex items-center justify-center text-xs text-slate-200">
                  Starting camera…
                </div>
              )}
              <div className="pointer-events-none absolute inset-6 border border-dashed border-teal-400/70 rounded-md flex items-end justify-center pb-2">
                <span className="text-[11px] bg-navy-950/70 text-teal-200 px-2 py-0.5 rounded">
                  Align all 10 reagent pads inside the frame under even lighting
                </span>
              </div>
            </>
          )}
        </div>

        <div className="px-5 py-3.5 bg-slate-50 border-t border-lab-border flex items-center justify-between gap-3">
          <button
            type="button"
            onClick={() => setFacingMode((m) => (m === 'environment' ? 'user' : 'environment'))}
            disabled={Boolean(error) || starting}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md border border-lab-border bg-white text-xs font-medium text-navy-800 hover:bg-slate-100 disabled:opacity-50"
          >
            <SwitchCamera className="w-3.5 h-3.5" />
            Switch Camera
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => {
                stopStream()
                onClose()
              }}
              className="px-3.5 py-2 rounded-md border border-lab-border bg-white text-xs font-medium text-slate-700 hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={handleCapture}
              disabled={Boolean(error) || starting}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-md bg-teal-600 hover:bg-teal-700 text-white text-xs font-medium disabled:opacity-50"
            >
              <Camera className="w-3.5 h-3.5" />
              Capture Photo
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
