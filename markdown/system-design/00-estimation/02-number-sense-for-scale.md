# Number Sense for Scale

![One upload workload connects daily counts, the separate peaks for API calls and file bytes, 30 TB of retention, a 40 MB burst backlog, and three servers for one-failure capacity.](assets/number-sense-for-scale/00-interview-number-sense.svg)

**(1)** Remember one conversion. About 100,000 events per day is 1 per second. Each step right multiplies both by ten. The shortcut gives rates about 14% low. Use 86,400 seconds when checking a capacity limit or deadline.

**(2)** Count active users for actions and total accounts for stored profiles. In this upload example, the API authorizes and completes each upload while the file goes directly to object storage. Estimate separate peaks for calls and bytes. Multiply calls/s by database operations per call to get database work. Retained bytes are logical payload before versions or copies. Estimate peak connections separately from the average online count.

**(3)** The height between arrival and processing rates is measured in MB/s. Multiply by the width in seconds to get the MB added to or drained from the queue. After the burst, divide the backlog by the spare processing rate. The queue shrinks only while processing exceeds arrivals.

**(4)** Divide each peak demand by the corresponding per-server capacity measured with both loads present. Round up the larger ratio, then add the number of servers you want to be able to lose. With one server down, the other two can process 50 MB/s, the capacity line in (3). This assumes an even distribution of work.

<details><summary>Why these layouts fit the numbers</summary>The ruler shows repeated factors of ten. The segmented bars show how many times the average each peak represents, and the capacity bars share a one-server reference. The rate plot shows how the gap changes over time and how its area becomes bytes. A Gantt chart fits the timing and overlap of activities such as upload, verification, and cleanup. A ring fits mutually exclusive shares of one total, such as how much disk space live data, older versions, and free space occupy.</details>

[Back-of-the-Envelope Estimation](01-back-of-the-envelope-estimation.md) · [Storage Families](../04-storage/01-storage-families.md)
