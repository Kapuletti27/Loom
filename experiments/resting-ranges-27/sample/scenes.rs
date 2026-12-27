
#[test]
fn a_settled_range_can_resume_with_an_empty_moving_part_at_either_edge() {
    let _guard = exclusive();
    WAIT.set(Some(EVERY));
    let mut bare = vec![Part::Wheel(10., 8.)];
    bare.extend((0..60).map(|at| Part::Block([(at % 10) as f32 * 11., 24. + (at / 10) as f32 * 10., 9., 9.], 2., 0x3390ec80)));
    let still = [&bare[..], &[Part::Block([64., 8., 18., 16.], 2., 0x208020cc)]].concat();
    for at in [bare.len(), still.len()] {
        let mut moving = still.clone();
        moving.insert(at, Part::Moving(59., 8.));
        let mut replacement = still.clone();
        replacement[bare.len()] = Part::Block([74., 8., 18., 16.], 2., 0xd08020cc);
        let scenes = [&still, &replacement, &moving, &moving, &moving, &still, &bare, &still];
        let shots: Vec<_> = scenes.iter().enumerate().map(|(step, scene)| whole_at(scene, 1.5, moment(step as u32 + 1))).collect();
        PARTS.set(bare.clone());
        let mut stand = Stand::new(Content::Parts, 1.5);
        for (step, scene) in scenes.iter().enumerate() {
            stand.pass(moment(step as u32 + 1));
            if step != 3 && step != 4 {
                stand.change(scene);
            }
            assert!(stand.pixels() == shots[step], "edge {at} at step {step}");
        }
    }
    WAIT.set(None);
}

#[test]
fn compare_desktop_range_work() {
    let _guard = exclusive();
    let clock = || -> u64 {
        std::fs::read_to_string("/proc/thread-self/schedstat").unwrap().split_whitespace().next().unwrap().parse().unwrap()
    };
    let mut base = vec![Part::Wheel(10., 8.)];
    base.extend((0..80).map(|at| Part::Block([(at % 10) as f32 * 11., 24. + (at / 10) as f32 * 8., 9., 7.], 2., 0x3390ec80)));
    let mut loaded = base.clone();
    loaded.extend((0..10).map(|at| Part::Block([42. + at as f32 * 7., 8., 6., 14.], 2., 0x208020cc)));
    let mut blink = loaded.clone();
    blink.push(Part::Block([114., 30., 2., 14.], 0., 0xff0000ff));
    for case in ["spinner", "one", "ten", "blinking", "typing"] {
        PARTS.set(base.clone());
        let mut stand = Stand::new(Content::Parts, 1.);
        stand.pass(moment(1));
        match case {
            "spinner" => (),
            "one" => { stand.change(&loaded[..base.len() + 1]); }
            _ => { stand.change(&loaded); }
        }
        for step in 2..=16 {
            stand.pass(moment(step));
        }
        let before = painted_items();
        let start = clock();
        let wall = std::time::Instant::now();
        for step in 1..=300 {
            stand.pass(moment(16 + step));
            let cadence = match case { "blinking" => 12, "typing" => 1, _ => 301 };
            if step % cadence == 0 {
                stand.change(if (step / cadence) % 2 == 1 { &blink } else { &loaded });
            }
        }
        let elapsed = wall.elapsed().as_nanos();
        let cpu = clock() - start;
        let painted = painted_items() - before;
        println!("MEASURE {case} {painted} {cpu} {elapsed}");
        assert!(painted >= COLORS.len() * 300);
    }
}
