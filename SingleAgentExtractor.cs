using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Text;
using System.Windows.Forms;

internal static class SingleAgentExtractor
{
    private static readonly byte[] Magic = Encoding.ASCII.GetBytes("MEIN_AGENT_SINGLE_PAYLOAD_V1");

    [STAThread]
    private static void Main()
    {
        try
        {
            var ownPath = Process.GetCurrentProcess().MainModule.FileName;
            var payload = ReadPayloadInfo(ownPath);
            var extractRoot = GetExtractRoot();
            var signaturePath = Path.Combine(extractRoot, "payload.signature");
            var signature = payload.Offset + ":" + payload.Length + ":" + File.GetLastWriteTimeUtc(ownPath).Ticks;

            if (!File.Exists(signaturePath) || File.ReadAllText(signaturePath) != signature)
            {
                if (Directory.Exists(extractRoot))
                {
                    Directory.Delete(extractRoot, true);
                }
                Directory.CreateDirectory(extractRoot);
                ExtractPayload(ownPath, payload, extractRoot);
                File.WriteAllText(signaturePath, signature, Encoding.UTF8);
            }

            var agentPath = Path.Combine(extractRoot, "Agent.exe");
            if (!File.Exists(agentPath))
            {
                throw new FileNotFoundException("Agent.exe wurde nach dem Entpacken nicht gefunden.", agentPath);
            }

            Process.Start(new ProcessStartInfo
            {
                FileName = agentPath,
                WorkingDirectory = extractRoot,
                UseShellExecute = false,
            });
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                "Der portable Agent konnte nicht gestartet werden.\n\n" + ex.Message,
                "Offline Lehrmittel Agent",
                MessageBoxButtons.OK,
                MessageBoxIcon.Error
            );
        }
    }

    private static string GetExtractRoot()
    {
        var overrideRoot = Environment.GetEnvironmentVariable("MEIN_AGENT_SINGLE_EXTRACT_ROOT");
        if (!string.IsNullOrWhiteSpace(overrideRoot))
        {
            return overrideRoot;
        }

        var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        if (string.IsNullOrWhiteSpace(localAppData))
        {
            localAppData = Path.GetTempPath();
        }
        return Path.Combine(localAppData, "OfflineLehrmittelAgent", "SingleRelease");
    }

    private static PayloadInfo ReadPayloadInfo(string ownPath)
    {
        using (var stream = File.OpenRead(ownPath))
        using (var reader = new BinaryReader(stream))
        {
            var footerLength = Magic.Length + 16;
            if (stream.Length < footerLength)
            {
                throw new InvalidDataException("In dieser EXE wurde kein eingebettetes Agent-Paket gefunden.");
            }

            stream.Seek(-footerLength, SeekOrigin.End);
            var footerMagic = reader.ReadBytes(Magic.Length);
            for (var i = 0; i < Magic.Length; i++)
            {
                if (footerMagic[i] != Magic[i])
                {
                    throw new InvalidDataException("Das eingebettete Agent-Paket ist ungueltig.");
                }
            }

            var offset = reader.ReadInt64();
            var length = reader.ReadInt64();
            if (offset <= 0 || length <= 0 || offset + length > stream.Length)
            {
                throw new InvalidDataException("Das eingebettete Agent-Paket hat ungueltige Positionsdaten.");
            }

            return new PayloadInfo(offset, length);
        }
    }

    private static void ExtractPayload(string ownPath, PayloadInfo payload, string extractRoot)
    {
        using (var file = File.OpenRead(ownPath))
        using (var bounded = new BoundedReadStream(file, 0, payload.Offset + payload.Length))
        using (var archive = new ZipArchive(bounded, ZipArchiveMode.Read))
        {
            foreach (var entry in archive.Entries)
            {
                var safeName = entry.FullName.Replace('/', Path.DirectorySeparatorChar);
                if (string.IsNullOrWhiteSpace(safeName))
                {
                    continue;
                }

                var targetPath = Path.GetFullPath(Path.Combine(extractRoot, safeName));
                var rootFullPath = Path.GetFullPath(extractRoot);
                if (!targetPath.StartsWith(rootFullPath + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)
                    && !targetPath.Equals(rootFullPath, StringComparison.OrdinalIgnoreCase))
                {
                    throw new InvalidDataException("Unsicherer Pfad im Agent-Paket: " + entry.FullName);
                }

                if (entry.FullName.EndsWith("/", StringComparison.Ordinal))
                {
                    Directory.CreateDirectory(targetPath);
                    continue;
                }

                var parent = Path.GetDirectoryName(targetPath);
                if (!Directory.Exists(parent))
                {
                    Directory.CreateDirectory(parent);
                }

                using (var source = entry.Open())
                using (var target = File.Create(targetPath))
                {
                    source.CopyTo(target);
                }
            }
        }
    }

    private sealed class PayloadInfo
    {
        public readonly long Offset;
        public readonly long Length;

        public PayloadInfo(long offset, long length)
        {
            Offset = offset;
            Length = length;
        }
    }

    private sealed class BoundedReadStream : Stream
    {
        private readonly Stream _baseStream;
        private readonly long _start;
        private readonly long _length;
        private long _position;

        public BoundedReadStream(Stream baseStream, long start, long length)
        {
            _baseStream = baseStream;
            _start = start;
            _length = length;
            _position = 0;
            _baseStream.Seek(_start, SeekOrigin.Begin);
        }

        public override bool CanRead { get { return true; } }
        public override bool CanSeek { get { return true; } }
        public override bool CanWrite { get { return false; } }
        public override long Length { get { return _length; } }

        public override long Position
        {
            get { return _position; }
            set { Seek(value, SeekOrigin.Begin); }
        }

        public override int Read(byte[] buffer, int offset, int count)
        {
            if (_position >= _length)
            {
                return 0;
            }

            var remaining = _length - _position;
            if (count > remaining)
            {
                count = (int)Math.Min(count, remaining);
            }

            _baseStream.Seek(_start + _position, SeekOrigin.Begin);
            var read = _baseStream.Read(buffer, offset, count);
            _position += read;
            return read;
        }

        public override long Seek(long offset, SeekOrigin origin)
        {
            long newPosition;
            if (origin == SeekOrigin.Begin)
            {
                newPosition = offset;
            }
            else if (origin == SeekOrigin.Current)
            {
                newPosition = _position + offset;
            }
            else
            {
                newPosition = _length + offset;
            }

            if (newPosition < 0)
            {
                throw new IOException("Negative Position im eingebetteten Agent-Paket.");
            }

            _position = newPosition;
            return _position;
        }

        public override void Flush() { }
        public override void SetLength(long value) { throw new NotSupportedException(); }
        public override void Write(byte[] buffer, int offset, int count) { throw new NotSupportedException(); }
    }
}
