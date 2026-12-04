use sha2::Digest;
use std::time::Instant;

const SAMPLES: [(&str, &str, &str, &str, u32); 3] = [
    ("p-256", "042927b10512bae3eddcfe467828128bad2903269919f7086069c8c4df6c732838c7787964eaac00e5921fb1498a60f4606766b3d9685001558d1a974e7341513e", "313233343030", "2ba3a8be6b94d5ec80a6d9d1190a436effe50d85a1eee859b8cc6af9bd5c2e184cd60b855d442f5b3c7b11eb6c4e0ae7525fe710fab9aa7c77a67f79e6fadd76", 1000),
    ("p-384", "042da57dda1089276a543f9ffdac0bff0d976cad71eb7280e7d9bfd9fee4bdb2f20f47ff888274389772d98cc5752138aa4b6d054d69dcf3e25ec49df870715e34883b1836197d76f8ad962e78f6571bbc7407b0d6091f9e4d88f014274406174f", "313233343030", "12b30abef6b5476fe6b612ae557c0425661e26b44b1bfe19daf2ca28e3113083ba8e4ae4cc45a0320abd3394f1c548d71840da9fc1d2f8f8900cf485d5413b8c2574ee3a8d4ca03995ca30240e09513805bf6209b58ac7aa9cff54eecd82b9f1", 200),
    ("p-521", "04005c6457ec088d532f482093965ae53ccd07e556ed59e2af945cd8c7a95c1c644f8a56a8a8a3cd77392ddd861e8a924dac99c69069093bd52a52fa6c56004a074508007878d6d42e4b4dd1e9c0696cb3e19f63033c3db4e60d473259b3ebe079aaf0a986ee6177f8217a78c68b813f7e149a4e56fd9562c07fed3d895942d7d101cb83f6", "313233343030", "004e4223ee43e8cb89de3b1339ffc279e582f82c7ab0f71bbde43dbe374ac75ffbef29acdf8e70750b9a04f66fda48351de7bbfd515720b0ec5cd736f9b73bdf864501d74a2f6d95be8d4cb64f02d16d6b785a1246b4ebd206dc596818bb953253245f5a27a24a1aae1e218fdccd8cd7d4990b666d4bf4902b84fdad123f941fe906d948", 100),
];

fn verifier(name: &str, key: &[u8], msg: &[u8], sig: &[u8]) -> Box<dyn Fn() -> bool> {
    use p256::ecdsa::signature::hazmat::PrehashVerifier;
    match name {
        "p-256" => {
            let k = p256::ecdsa::VerifyingKey::from_sec1_bytes(key).unwrap();
            let s = p256::ecdsa::Signature::from_slice(sig).unwrap();
            let d = sha2::Sha256::digest(msg).to_vec();
            Box::new(move || k.verify_prehash(&d, &s).is_ok())
        }
        "p-384" => {
            let k = p384::ecdsa::VerifyingKey::from_sec1_bytes(key).unwrap();
            let s = p384::ecdsa::Signature::from_slice(sig).unwrap();
            let d = sha2::Sha384::digest(msg).to_vec();
            Box::new(move || k.verify_prehash(&d, &s).is_ok())
        }
        _ => {
            let k = p521::ecdsa::VerifyingKey::from_sec1_bytes(key).unwrap();
            let s = p521::ecdsa::Signature::from_slice(sig).unwrap();
            let d = sha2::Sha512::digest(msg).to_vec();
            Box::new(move || k.verify_prehash(&d, &s).is_ok())
        }
    }
}

fn main() {
    for (name, key, msg, sig, rounds) in SAMPLES {
        let verify = verifier(name, &hex::decode(key).unwrap(), &hex::decode(msg).unwrap(), &hex::decode(sig).unwrap());
        let start = Instant::now();
        assert!(verify(), "{name} verify failed");
        let first = start.elapsed();
        let start = Instant::now();
        for _ in 0..rounds {
            assert!(verify(), "{name} verify failed");
        }
        let per = start.elapsed().as_nanos() / rounds as u128 / 1000;
        println!("ecdsa {name} verify: {per} us per call, first call {} us", first.as_micros());
    }
}
