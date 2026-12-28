//! Which of this machine's ports the other devices reach.
//!
//! On a PS5 that lets friends in, the network is shared with people who should
//! get the helper, which decides about each of them, and nothing else: not the
//! payload manager, not files. Remote Play's ports open only while the helper
//! says so, so ending a friend's stream there ends it for good.

use std::sync::atomic::{AtomicU8, Ordering};

/// The Orbit Play helper's own port.
pub const HELPER_PORT: u16 = 34179;

static REACH: AtomicU8 = AtomicU8::new(0);

/// From now on only the helper's port, and Remote Play's while it is `open`.
pub fn helper_only(remote_play: bool) {
    REACH.store(if remote_play { 2 } else { 1 }, Ordering::Relaxed);
}

pub fn allows(port: u16) -> bool {
    reaches(REACH.load(Ordering::Relaxed), port)
}

fn reaches(reach: u8, port: u16) -> bool {
    match reach {
        0 => true,
        1 => port == HELPER_PORT,
        _ => crate::state::REMOTE_PLAY.iter().any(|&(_, open)| open == port),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn friends_reach_the_helper_and_remote_play_only() {
        assert!(reaches(0, 8084) && reaches(0, 34179));
        assert!(reaches(1, 34179) && !reaches(1, 9295) && !reaches(1, 8084));
        for port in [9295, 9296, 9297, 9302, 34179] {
            assert!(reaches(2, port));
        }
        for port in [21, 2121, 3232, 8084, 9021, 34182] {
            assert!(!reaches(2, port));
        }
    }
}
