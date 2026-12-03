# Video Files and Encoding

Object storage keeps `surf.mov` as 1.5 GB of bytes. To encode the section from 3:30 to 4:00, a worker has to find the right bytes and turn them back into pictures. Object storage can return any range of bytes, but doesn't know which ones belong to which picture. The video file has that information.

This note explains how a video is compressed, how its file is organized, and how a worker finds one frame. [Video Streaming](../10-problems/05-video-streaming.md) uses these ideas to upload, encode and play videos.

![Object storage holds bytes. The container organizes the bytes into boxes and tracks. A decoder turns the encoded frames into pictures.](assets/video-files-and-encoding/01-layers.svg)

## 1. How object storage sees a file

Object storage handles a video, PDF and ZIP file the same way. It stores their bytes under a key, along with metadata such as `Content-Type`. It doesn't need to understand the file's contents.

Each file format has its own structure. A ZIP file has a list of the files inside it. A video file has encoded pictures and sound, along with the information needed to play them. Frames, keyframes and GOPs are part of the encoded video. The index is part of the video file.

Object storage can return part of a completed object. Software that understands the format decides which bytes to request.

## 2. Frames and encoding

A **frame** is one picture in a video. `surf.mov` is 10 minutes long and has 30 frames a second, or 18,000 frames. Its resolution is 1920 × 1080. This estimate uses 8-bit **4:2:0** color, a common format that stores less color detail than brightness. It needs 1.5 bytes per pixel:

```text
One frame       1920 × 1080 × 1.5 bytes      = 3.1 MB
One second      3.1 MB × 30                  = 93 MB, or 746 Mbit/s
Ten minutes     93 MB × 600                  = 56 GB
surf.mov        20 Mbit/s × 600 seconds      = 1.5 GB
```

- **Encoding** compresses frames. Video encoding usually loses some detail.
- **Decoding** turns the compressed data back into pictures.
- **Transcoding** decodes a video and encodes it again. Maya's phone has already encoded `surf.mov`, so Vireo transcodes it to make the 1080p, 720p and other versions. The Video Streaming note calls this encoding for short.

A **codec** is a method for compressing and decompressing video, such as H.264, HEVC or AV1. It can reduce the size in two ways. It can compress similar areas within one picture, and it can avoid storing the same details again when nearby pictures look alike. [MDN's codec guide](https://developer.mozilla.org/en-US/docs/Web/Media/Guides/Formats/Video_codecs) explains both.

## 3. Keyframes and other frames

A **keyframe** can be decoded without another frame. Most other frames store how they differ from nearby frames. There are [three common types](https://aws.amazon.com/blogs/media/part-1-back-to-basics-gops-explained/):

| Type | What it can use | Can it be decoded by itself? |
| --- | --- | --- |
| **I-frame** | only its own picture data | yes |
| **P-frame** | earlier frames | no |
| **B-frame** | earlier and later frames | no |

This note treats an I-frame and a keyframe as the same thing. H.264 and HEVC also have **IDR frames**. Frames decoded after an IDR frame can't use frames from before it. A normal I-frame doesn't have to stop them from doing that. The HLS rules in the Video Streaming note require each video segment to start with an IDR frame.

Suppose B2 and B3 both use I1 and P4. A viewer sees the frames in number order, but the decoder needs P4 before it can decode B2 or B3:

```text
Display order     I1   B2   B3   P4
Decode order      I1   P4   B2   B3
```

The video stores the frames in decode order, with the timing needed to show them in display order. If both orders are the same, this extra timing isn't needed.

## 4. Groups of pictures

A **group of pictures (GOP)** starts with a keyframe and continues until just before the next one. These diagrams show frames in display order:

![In a closed GOP, frames 2 to 4 use only frames in their own GOP. In an open GOP, frame 4 can also use keyframe 5 in the next GOP.](assets/video-files-and-encoding/02-gops.svg)

In a **closed GOP**, every frame uses only frames in its own GOP. In an **open GOP**, a frame can use one from another GOP. [AWS MediaConvert](https://docs.aws.amazon.com/mediaconvert/latest/ug/video-quality.html) uses the same definitions.

In the open GOP, frame 4 uses keyframe 5 from the next one. If you cut the video between them, frame 4 can't be decoded. Cutting before a keyframe isn't always enough, so Vireo uses closed GOPs.

Shorter GOPs give you more places to cut a video or start decoding it. They usually need more data because keyframes tend to be larger than other frames. Vireo puts a keyframe every two seconds, and a playback segment starts at every third one.

## 5. Codecs and containers

A **codec** compresses the video or audio. A **container** stores one or more video, audio or text tracks together, with the information needed to play them. MP4 and MOV are containers. An MP4 can contain H.264, HEVC or AV1 video, so its extension doesn't tell you which codec it uses.

MP4 and MOV files are made of **boxes**. Apple's QuickTime docs call them **atoms**. Each box has a size and a four-character type, and some contain other boxes:

| Box | What it holds |
| --- | --- |
| `ftyp` | the file's type and compatible formats |
| `moov` | track information, decoder settings and the index |
| `mdat` | encoded video and audio |

Software needs `moov` to understand the data in [`mdat`](https://developer.apple.com/documentation/quicktime-file-format/movie_data_atom). In a regular file, `moov` can come before or after `mdat`. When it's at the end, a worker needs to read that part of the file before it can find the frames. That's why a byte-based upload part might not be useful by itself. The first part of `surf.mov`, for example, might not include `moov`.

## 6. The index inside a video file

In a regular MP4 or MOV, the **index** is a set of tables in each track's `stbl` box. The path to it is `moov` → `trak` → `mdia` → `minf` → `stbl`. For video, a **sample** is usually one encoded frame. The [sample tables](https://developer.apple.com/documentation/quicktime-file-format/sample_table_atom) include:

| Table | What it tells you |
| --- | --- |
| `stsd` | which codec is used, and its decoder settings |
| `stts` | how long each sample lasts, in decode order |
| `ctts` | how display times differ from decode times, when [the orders differ](https://developer.apple.com/documentation/quicktime-file-format/composition_offset_atom) |
| `stss` | [which samples are keyframes](https://developer.apple.com/documentation/quicktime-file-format/sync_sample_atom) |
| `stsz` | [how many bytes are in each sample](https://developer.apple.com/documentation/quicktime-file-format/sample_size_atom) |
| `stsc` | how many samples are in each chunk |
| `stco` or `co64` | [where each chunk starts](https://developer.apple.com/documentation/quicktime-file-format/chunk_offset_atom) in the file |

`stsd` describes the data, while the other tables help find samples and their times. Here, a **chunk** is a group of samples stored together in the file. It's different from Vireo's 30-second encoding chunk.

Samples and chunks are numbered from 1. If `stss` is missing, every sample can be used as a starting point. These tables don't list GOPs directly. `stss` shows where keyframes are, but doesn't say whether the GOPs are open or closed.

## 7. Finding a frame in a real file

macOS 26.7.1 includes a small MOV file called `SiriEducationHomeButton_3x_Light.mov`. It's 477,395 bytes, with one HEVC video track. The track has 200 frames at 60 frames a second. This example uses values from the file itself:

![The file has ftyp, wide and mdat boxes, then moov at byte 471,225. To show frame 133, a worker finds keyframe 121 at byte 289,493. It reads 47,427 bytes, decodes frames 121 to 133, and shows frame 133.](assets/video-files-and-encoding/03-finding-a-frame.svg)

The four top-level boxes are:

```text
ftyp   byte 0               20 bytes
wide   byte 20               8 bytes   reserved space
mdat   byte 28         471,197 bytes   encoded video
moov   byte 471,225      6,170 bytes   track information and index
```

The index is at the end. The file has keyframes at samples 1, 31, 61, 91, 121, 151 and 181, or one every half second. On average, each keyframe is 33,154 bytes and each other frame is 1,239 bytes. Other videos can have very different sizes.

To find the picture at 2.2 seconds:

1. **Find the frame by time.** The track uses 60,000 time units a second, and `stts` says each frame lasts 1,000. At 2.2 seconds, the time is 132,000. Dividing by 1,000 gives 132, so 132 frames come before this one. Samples start at 1, so this is **frame 133**. There's no `ctts` table, so the display and decode orders are the same. The file also has an **edit list**, which can change when parts of a track play. This one plays the track from the start at normal speed, so it doesn't change this calculation.
2. **Find where to start decoding.** `stss` shows that the last keyframe at or before 133 is **121**.
3. **Find its chunk.** `stsc` says that chunks 1 to 3 each have 60 samples, and chunk 4 has 20. Frame 121 is the first sample in **chunk 3**.
4. **Find the bytes.** `stco` says chunk 3 starts at byte **289,493**. Add the sizes of samples 121 to 133 from `stsz` to get 47,427 bytes. The worker reads bytes **289,493 to 336,919**, including both ends.
5. **Decode the frames.** The worker uses the settings in `stsd`, decodes frames 121 to 133, and discards the first 12 pictures. The remaining picture is frame 133.

This example reads about 10% of the file, plus the boxes it needs to find the frame. In object storage, the worker can use range requests for both. If a file has both video and audio, their chunks can be mixed together. The video frames a worker needs may then be in several separate byte ranges.

The same method works for `surf.mov`. To encode from 3:30, the worker might find that the last keyframe is at 3:27.4. It starts decoding there and discards the pictures before 3:30. With an open GOP, it may have to start even earlier. If the display order is different, it also needs `ctts`.

## 8. Fragmented MP4

In a regular MP4, one `moov` box contains the index for the full track. **Fragmented MP4 (fMP4)** divides the media and most of its sample information into smaller pieces:

```text
ftyp   moov   |   moof   mdat   |   moof   mdat   |   ...
setup         |   fragment 1    |   fragment 2    |
```

The setup data, called the **initialization segment**, has `ftyp` and `moov`. Each `moof` box describes samples in the media data that follows. The [W3C format for browsers](https://www.w3.org/TR/mse-byte-stream-format-isobmff/) uses one `moof` followed by one or more `mdat` boxes. A streaming playlist can list the byte range of each segment, so a player doesn't need an index for the full video first.

A fragment by itself isn't always a complete video file. The player still needs the initialization segment. To start at a fragment, it also needs a suitable keyframe. In Video Streaming, each playback segment starts with one and uses the same initialization data as the rest of its rendition.

## 9. Check yourself

<details><summary>1. Does object storage know where the keyframes are in an MP4?</summary>No. It stores and returns bytes. Software reads the MP4's index to find the keyframes, then requests the bytes it needs.</details>

<details><summary>2. What's the difference between H.264 and MP4?</summary>H.264 is a codec that compresses video. MP4 is a container that organizes video, audio and the information needed to play them. An MP4 can use H.264 or another codec.</details>

<details><summary>3. B2 uses I1 and P4. Why does the decoder need P4 first?</summary>B2 uses information from P4, even though P4 appears later. Frames are stored in decode order, and the file has the timing needed to display them in the right order.</details>

<details><summary>4. A video is cut just before keyframe 5. Why might frame 4 still not decode?</summary>In an open GOP, frame 4 may use keyframe 5, which is now in the other piece. A closed GOP prevents this, because its frames don't use frames from another GOP.</details>

<details><summary>5. In the real file, why does the worker read from frame 121 to show frame 133?</summary>Frame 133 isn't a keyframe, so it depends on other frames. The stss table shows that frame 121 is the last keyframe at or before it. The worker decodes frames 121 to 133, then discards the first 12 pictures.</details>

<details><summary>6. The first part of a multipart upload has only mdat data because moov is at the end. Why might a worker be unable to start?</summary>Without moov, it doesn't have the track's decoder settings or sample tables, so it can't reliably find the frames. Waiting for the full object lets it read moov and request the bytes it needs. Fragmented MP4 and upload segments organize this information differently.</details>

## 10. Quick reference

| Term | Meaning |
| --- | --- |
| Frame | one picture in a video |
| Encode, decode, transcode | compress; turn back into pictures; decode and encode again |
| Codec | a compression method, such as H.264, HEVC or AV1 |
| Keyframe | a frame that can be decoded without another frame |
| GOP | a keyframe and the frames before the next one |
| Closed GOP | a GOP whose frames only use frames in the same GOP |
| Container | a file format that organizes media tracks, such as MP4 or MOV |
| `mdat` | the encoded media |
| `moov` | track information, decoder settings and, in a regular file, the full index |
| Fragmented MP4 | setup data followed by fragments, which each have a `moof` and media data |

## 11. Related notes

- [Video Streaming](../10-problems/05-video-streaming.md) explains encoding chunks, playback segments and adaptive bitrate streaming.
- [Object Storage](../10-problems/08-object-storage.md) explains how objects and multipart uploads are stored.
- [Storage Families](01-storage-families.md#object-storage) explains when to use object storage.eibcccjfccfildddhegteglkutgkjhddbenigbdbektj
- 
