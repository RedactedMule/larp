//! The cascade shadow tile list (table 0 +0x780): an R32_UINT view of packed tile coordinates
//! and flag bits, written by the raster classification replacement
//! (`shaders/replace/b8f3f7979d6bbc50`) and read and marked by the cascade classifier's
//! (`shaders/replace/191ecaed66eea3b1`). Read or written through a float view, the bits pass
//! a format conversion (and the float4 load needs an optional typed UAV load format), so both
//! replacements take that view as `RWBuffer<uint>` and move the words as they are. The
//! translated classifiers take the same view as uint too (`uint_buffer` in
//! `crates/larp-shader/src/emit/by_hash.rs`); `shaders/replace/README.md` states the rule.

const WRITER: &str = include_str!("../../../shaders/replace/b8f3f7979d6bbc50.compute.hlsl");
const READER: &str = include_str!("../../../shaders/replace/191ecaed66eea3b1.compute.hlsl");

/// The one line of `source` whose code (leading spaces left out) starts with `start`.
fn line<'a>(source: &'a str, start: &str) -> &'a str {
    let found: Vec<&str> = source
        .lines()
        .filter(|l| l.trim_start().starts_with(start))
        .collect();
    assert_eq!(found.len(), 1, "one line starting {start:?}: {found:?}");
    found[0]
}

#[test]
fn the_classifier_reads_and_marks_the_tile_list_as_unsigned_words() {
    let view = line(READER, "RWBuffer<");
    assert!(
        view.starts_with("RWBuffer<uint> heap_rwbuffer(uint i)"),
        "{view}"
    );
    for helper in ["uint typed_rw_x(", "void typed_rw_store("] {
        let body = line(READER, helper);
        assert!(body.contains("heap_rwbuffer("), "{body}");
        assert!(
            !body.contains("asfloat") && !body.contains("asuint"),
            "{body}"
        );
    }
}

#[test]
fn the_raster_classifier_writes_the_tile_list_as_unsigned_words() {
    let view = line(WRITER, "RWBuffer<");
    assert!(
        view.trim_start().starts_with("RWBuffer<uint> words ="),
        "{view}"
    );
    let code: Vec<&str> = WRITER
        .lines()
        .filter(|l| !l.trim_start().starts_with("//"))
        .collect();
    let read = code.iter().filter(|l| l.contains("words[")).count();
    assert!(read >= 2, "the list's load and stores: {read}");
    for l in code.iter().filter(|l| l.contains("words[")) {
        assert!(!l.contains("asfloat") && !l.contains("asuint"), "{l}");
    }
}
