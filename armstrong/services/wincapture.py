"""Windows audio capture helper, run as its own small process: python -m armstrong.services.wincapture <rate>
Writes the computer's sound output (WASAPI loopback) to stdout as mono 16-bit samples. Keeping the audio library
in a separate process means it can never interfere with ARMSTRONG's window or keyboard."""
import array
import sys


def main():
    rate_out = int(sys.argv[1]) if len(sys.argv) > 1 else 22050
    import pyaudiowpatch as pa
    out = sys.stdout.buffer
    with pa.PyAudio() as p:
        lb = p.get_default_wasapi_loopback()
        ch, rate = int(lb["maxInputChannels"]), int(lb["defaultSampleRate"])
        step = max(1, round(rate / rate_out))
        stream = p.open(format=pa.paInt16, channels=ch, rate=rate, input=True, input_device_index=lb["index"], frames_per_buffer=1024)
        try:
            while True:
                a = array.array("h")
                a.frombytes(stream.read(1024, exception_on_overflow=False))
                mono = array.array("h", (int(sum(a[i:i + ch]) / ch) for i in range(0, len(a) - ch + 1, ch * step)))
                out.write(mono.tobytes())
                out.flush()
        except (BrokenPipeError, OSError, KeyboardInterrupt):
            pass
        finally:
            stream.close()


if __name__ == "__main__":
    main()
