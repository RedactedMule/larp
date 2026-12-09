//! The cascade shadow classifier's replacement (`shaders/replace/191ecaed66eea3b1`) and the
//! tile list it reads and marks (table 0 +0x780): an R32_UINT view of packed tile
//! coordinates and flag bits. Read or written through a float view, the bits pass a format
//! conversion (and the float4 load needs an optional typed-UAV load format), so the
//! replacement must take that view as `RWBuffer<uint>` and move the words as they are.

const SOURCE: &str = include_str!("../../../shaders/replace/191ecaed66eea3b1.compute.hlsl");

/// The one line of `SOURCE` that starts with `start`.
fn line(start: &str) -> &'static str {
    let found: Vec<&str> = SOURCE.lines().filter(|l| l.starts_with(start)).collect();
    assert_eq!(found.len(), 1, "one line starting {start:?}: {found:?}");
    found[0]
}

#[test]
fn the_tile_list_is_read_and_written_as_unsigned_words() {
    assert!(line("RWBuffer<").starts_with("RWBuffer<uint> heap_rwbuffer(uint i)"));
    for helper in ["uint typed_rw_x(", "void typed_rw_store("] {
        let body = line(helper);
        assert!(body.contains("heap_rwbuffer("), "{body}");
        assert!(
            !body.contains("asfloat") && !body.contains("asuint"),
            "{body}"
        );
    }
}
