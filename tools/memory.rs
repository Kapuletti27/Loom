#[test]
fn in_memory_h264() {
    use windows::Storage::Streams::{DataReader, InMemoryRandomAccessStream};
    let id = LAST.fetch_add(1, Ordering::Relaxed);
    let (sender, rx) = channel();
    LISTENERS.lock().unwrap().insert(id, sender);
    let fmt = format(10, 1, 3);
    exports().insert(
        id,
        Export {
            width: fmt.width as usize,
            height: fmt.height as usize,
            cancelled: false,
            source: None,
            waiting: None,
        },
    );
    let stream = InMemoryRandomAccessStream::new().unwrap();
    let worker = thread::spawn(move || {
        for index in 0..10 {
            assert_eq!(
                rx.recv_timeout(Duration::from_secs(15)).unwrap(),
                Event::Wanted
            );
            loom_video_frame(
                id,
                &quarters(index),
                index as i64 * SECOND / 10,
                SECOND / 10,
            );
        }
        assert_eq!(
            rx.recv_timeout(Duration::from_secs(15)).unwrap(),
            Event::Wanted
        );
        loom_video_end(id);
    });
    let result = encode(id, &stream.cast().unwrap(), fmt, on_wanted);
    LISTENERS.lock().unwrap().remove(&id);
    exports().remove(&id);
    result.unwrap();
    worker.join().unwrap();
    let count = u32::try_from(stream.Size().unwrap()).unwrap();
    let reader = DataReader::CreateDataReader(&stream.GetInputStreamAt(0).unwrap()).unwrap();
    assert_eq!(reader.LoadAsync(count).unwrap().join().unwrap(), count);
    let mut bytes = vec![0; count as usize];
    reader.ReadBytes(&mut bytes).unwrap();
    let frames: u32 = table(&bytes, b"stts", 2).iter().map(|e| e[0]).sum();
    assert_eq!(frames, 10);
    assert_eq!(table(&bytes, b"stss", 1).concat(), [1, 4, 7, 10]);
    assert!(boxes(&bytes, b"ctts").is_empty());
    assert!(
        bytes
            .windows(14)
            .any(|s| s == b"colrnclx\0\x01\0\x01\0\x01")
    );
    eprintln!("H.264 encoded {frames} frames in {count} bytes");
}
