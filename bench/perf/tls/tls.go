package main

import (
	"bytes"
	"crypto"
	"crypto/aes"
	"crypto/cipher"
	"crypto/ecdh"
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rsa"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/hex"
	"fmt"
	"math/big"
	"os"
	"strconv"
	"time"

	"golang.org/x/crypto/chacha20poly1305"
)

func millis(d time.Duration) string {
	return fmt.Sprintf("%d.%d ms", d.Milliseconds(), d.Microseconds()/100%10)
}

func benchAEAD(name string, aead cipher.AEAD, nonce, data []byte) {
	start := time.Now()
	sealed := aead.Seal(nil, nonce, data, nil)
	middle := time.Now()
	opened, err := aead.Open(nil, nonce, sealed, nil)
	finish := time.Now()
	if err != nil || !bytes.Equal(opened, data) {
		fmt.Fprintln(os.Stderr, name, "round trip failed")
		os.Exit(1)
	}
	fmt.Printf("%s %d MB: seal %s, open %s\n", name, len(data)>>20, millis(middle.Sub(start)), millis(finish.Sub(middle)))
	start = time.Now()
	_, err = aead.Open(sealed[:0], nonce, sealed, nil)
	if err != nil {
		fmt.Fprintln(os.Stderr, name, "in-place open failed")
		os.Exit(1)
	}
	fmt.Printf("%s %d MB in place: open %s\n", name, len(data)>>20, millis(time.Since(start)))
}

type signatureSample struct {
	name, scheme, hash, curve string
	exponent                  int
	key, message, signature   string
	rounds                    int
}

var signatureSamples = []signatureSample{
	{"rsa-2048 pkcs1v15", "Pkcs1v15", "Sha256", "P256", 65537, "00a2b451a07d0aa5f96e455671513550514a8a5b462ebef717094fa1fee82224e637f9746d3f7cafd31878d80325b6ef5a1700f65903b469429e89d6eac8845097b5ab393189db92512ed8a7711a1253facd20f79c15e8247f3d3e42e46e48c98e254a2fe9765313a03eff8f17e1a029397a1fa26a8dce26f490ed81299615d9814c22da610428e09c7d9658594266f5c021d0fceca08d945a12be82de4d1ece6b4c03145b5d3495d4ed5411eb878daf05fd7afc3e09ada0f1126422f590975a1969816f48698bcbba1b4d9cae79d460d8f9f85e7975005d9bc22c4e5ac0f7c1a45d12569a62807d3b9a02e5a530e773066f453d1f5b4c2e9cf7820283f742b9d5", "", "840f5dac53106dd1f9c57219224cf51289290c42f20466875ba8e830ac5690e541536fcc8ab03b731f82bf66d83f194e7e180b3963ec7a2f3f7904a7ce49aed47da4d4b79421eaf937d301b3e696169297b797c32c076a12be4de0b58e003c5123051a84a10c62f8dac2f42a8640008eb3c7cccd6760ff5b51b689763922582845f048fb8150e5a7a6ca2eccc7bdc85349ad5b26c52137a79fa3fe5c29ab5cd7615013219c1941b6708e9c3c23feff5febaf0c8ebca5750b54e3e6e99a3e876b396f27860b7f3ec4e9191703c6332d944f6f69751167680c79c4f6b57f1cc8755d24b6ec158ccdbacdb23107a33cb6b332516c13274d1f9dccc21dced869e486", 2000},
	{"rsa-4096 pkcs1v15", "Pkcs1v15", "Sha256", "P256", 65537, "00956353ecb7561945dc5544e4602466078c93f28507701ffd39e2a9813c8ac8740e6ad61c955d484e513b3dcea527e001a018ee2c207c1806a96763280236cd3c820dff79837c9b709cb4b522d3ddbc9192242259c43be75ea244d37ccfa8a4c75024a2cf7cc76e842ea69cc7ca1227405b070047387a5068e4976e4b8ed5f9aadd7b4db024fbb8d7bd8a040d8f6610c1c6eb1d4b606dfd182235d0360880304d5a750603af0c424b8c8e6dbc12c3697d2d609c97547e774e2e362ea96d1690dc9432112c535258b3db2c4c32ad510d6c07ad0788357883869efb8b629298724847925cf42b34386be700f02903db5852276bee2370941f397bdc3905e30964a0b5e73602703340960c3ed6078263b611f197955fecce4b9a32e43cd1d2e5e87c4ceb65edc8853a7ee31d28e16e5adffb8ac7b760fbfc63d5f174f4d0936461dbb12c964a6b6d6cee752e5fca1ab4a9fd238dd3e8860a1d763d2019f9e7b99ed7666d4e038710f90e0093bc566987d6c0092f571376e705b342d066c54e6e2578927b92c1f0928de44e9a6e1f49b907c6aa4f605ec9c398d55df81c67373b03cc8110162fb417f96fd321048647dfcbb392455115cd912ea83351853e6a185284648842adcbd25e67174a3b93b8a64ce2ce9de0e8577b8b662ce32e2565782665dd38e5bb5fcc4fe12e4320dab7773b545a09c6d39d9dbad459f21f3e624ee6ed", "", "368105195f0dc82c2cd37e8edc6ddc0c983dc13ddcf6f9db9a24b52921e5280319a1bcf797f774066d643e5c99b811f0ad9df2a3f430f4848a03ddb97e06daa4d01ddd50bf2b638935cd26b19d6ffccba884a4e7cba35830c6cc5ccce38bc0fcc4ea421347e241711a551c67923b3daaf2e9c51635d416cc2393a9a4f108f84f26990c11dbaacea75e39dc6082b539cd2c0c8dda6c78cbad12e14a352b9dd5c92a3702d8538fcce0e92e26489ea83d75c174ab671210fbc6c397be2167864b519b5136d23a4363ef773ebc140e1da4b0a788d7b1f15a300375ee42b27261675fdfc60c29bab7022dc2e624c7d1f31e278ac089c5880e701bec41f63c8f897c0cecc5eff0a801dbc58d7d4df6e860c20e61f31d9ab2d50e8fbec7471070d8ed06c4c9c725cb63afde0cc4475d3dcb7dcad7eabd874ddf7294cd9d2a66b13b6367a14dfe3827da0c6c8b9e734deece80fd79609ce5ce0a16de6610fd04a09b0b2411bae2bc3222ab4c02867838d0c8346c60589e6204b226efb401841fb95da05ff32989ef935425b943d1b5d2f8af5113491a36c60a98c90b6453144f5fe00a0df3de8d02f0f59c7b94ddc7c8895b1dff8d88f69a9a2cfbb55eda0837800950601fc9e230a5514c9674fb576df8391c51ba0febc29c267462ed5337326b6f40d243ad7d81459ecabbd00126b2142e6ba10d9f903a9918d2280c63ee84b47062e1", 400},
	{"rsa-2048 pss", "Pss", "Sha256", "P256", 65537, "00a2b451a07d0aa5f96e455671513550514a8a5b462ebef717094fa1fee82224e637f9746d3f7cafd31878d80325b6ef5a1700f65903b469429e89d6eac8845097b5ab393189db92512ed8a7711a1253facd20f79c15e8247f3d3e42e46e48c98e254a2fe9765313a03eff8f17e1a029397a1fa26a8dce26f490ed81299615d9814c22da610428e09c7d9658594266f5c021d0fceca08d945a12be82de4d1ece6b4c03145b5d3495d4ed5411eb878daf05fd7afc3e09ada0f1126422f590975a1969816f48698bcbba1b4d9cae79d460d8f9f85e7975005d9bc22c4e5ac0f7c1a45d12569a62807d3b9a02e5a530e773066f453d1f5b4c2e9cf7820283f742b9d5", "", "4f01e0c12b08625ecac89a69231906edf826380f37c959a96690d046316d68ffce9d5c471694fcebfc6b45534864689256e4fc81c78e583f675d0c94b449647451e81beff01a11a516d5e5ce3f1a910437cb8a3a5096b19fb15f4524a35b23d89cdba12cf5b71aac1047b28c562df7c5542c34ce23a182cf7e0e231934b17294799d44877a1d68ef1b8f073619b7618e6b7c22db20030d98cf591ffc3d4da5f58613ecd5ecfc3b40a1d02f40891ca43695cd4c088b05a8054c89c595a47e274816f35384226f74459ee63e25a1bfc03c360490552ec38343f8ace502f065303b00bc0ec320711b211fde92e57feb9013c3609342495ec0d7cabdec21e54acc38", 2000},
	{"ecdsa p-256", "Ecdsa", "Sha256", "P256", 0, "042927b10512bae3eddcfe467828128bad2903269919f7086069c8c4df6c732838c7787964eaac00e5921fb1498a60f4606766b3d9685001558d1a974e7341513e", "313233343030", "2ba3a8be6b94d5ec80a6d9d1190a436effe50d85a1eee859b8cc6af9bd5c2e184cd60b855d442f5b3c7b11eb6c4e0ae7525fe710fab9aa7c77a67f79e6fadd76", 1000},
	{"ecdsa p-384", "Ecdsa", "Sha384", "P384", 0, "042da57dda1089276a543f9ffdac0bff0d976cad71eb7280e7d9bfd9fee4bdb2f20f47ff888274389772d98cc5752138aa4b6d054d69dcf3e25ec49df870715e34883b1836197d76f8ad962e78f6571bbc7407b0d6091f9e4d88f014274406174f", "313233343030", "12b30abef6b5476fe6b612ae557c0425661e26b44b1bfe19daf2ca28e3113083ba8e4ae4cc45a0320abd3394f1c548d71840da9fc1d2f8f8900cf485d5413b8c2574ee3a8d4ca03995ca30240e09513805bf6209b58ac7aa9cff54eecd82b9f1", 200},
	{"ecdsa p-521", "Ecdsa", "Sha512", "P521", 0, "04005c6457ec088d532f482093965ae53ccd07e556ed59e2af945cd8c7a95c1c644f8a56a8a8a3cd77392ddd861e8a924dac99c69069093bd52a52fa6c56004a074508007878d6d42e4b4dd1e9c0696cb3e19f63033c3db4e60d473259b3ebe079aaf0a986ee6177f8217a78c68b813f7e149a4e56fd9562c07fed3d895942d7d101cb83f6", "313233343030", "004e4223ee43e8cb89de3b1339ffc279e582f82c7ab0f71bbde43dbe374ac75ffbef29acdf8e70750b9a04f66fda48351de7bbfd515720b0ec5cd736f9b73bdf864501d74a2f6d95be8d4cb64f02d16d6b785a1246b4ebd206dc596818bb953253245f5a27a24a1aae1e218fdccd8cd7d4990b666d4bf4902b84fdad123f941fe906d948", 100},
}

func unhex(text string) []byte {
	out, err := hex.DecodeString(text)
	if err != nil {
		panic(err)
	}
	return out
}

func digestOf(name string, message []byte) (crypto.Hash, []byte) {
	switch name {
	case "Sha384":
		sum := sha512.Sum384(message)
		return crypto.SHA384, sum[:]
	case "Sha512":
		sum := sha512.Sum512(message)
		return crypto.SHA512, sum[:]
	}
	sum := sha256.Sum256(message)
	return crypto.SHA256, sum[:]
}

func sampleVerifier(sample signatureSample) func() bool {
	hash, digest := digestOf(sample.hash, unhex(sample.message))
	key := unhex(sample.key)
	signature := unhex(sample.signature)
	switch sample.scheme {
	case "Pkcs1v15", "Pss":
		public := &rsa.PublicKey{N: new(big.Int).SetBytes(key), E: sample.exponent}
		if sample.scheme == "Pss" {
			options := &rsa.PSSOptions{SaltLength: rsa.PSSSaltLengthEqualsHash}
			return func() bool { return rsa.VerifyPSS(public, hash, digest, signature, options) == nil }
		}
		return func() bool { return rsa.VerifyPKCS1v15(public, hash, digest, signature) == nil }
	}
	curves := map[string]elliptic.Curve{"P256": elliptic.P256(), "P384": elliptic.P384(), "P521": elliptic.P521()}
	public, err := ecdsa.ParseUncompressedPublicKey(curves[sample.curve], key)
	if err != nil {
		panic(err)
	}
	size := len(signature) / 2
	r := new(big.Int).SetBytes(signature[:size])
	s := new(big.Int).SetBytes(signature[size:])
	return func() bool { return ecdsa.Verify(public, digest, r, s) }
}

func benchSignature(sample signatureSample) {
	verify := sampleVerifier(sample)
	start := time.Now()
	if !verify() {
		fmt.Fprintln(os.Stderr, sample.name, "verify failed")
		os.Exit(1)
	}
	first := time.Since(start)
	start = time.Now()
	for i := 0; i < sample.rounds; i++ {
		if !verify() {
			fmt.Fprintln(os.Stderr, sample.name, "verify failed")
			os.Exit(1)
		}
	}
	perCall := time.Since(start).Nanoseconds() / int64(sample.rounds) / 1000
	fmt.Printf("%s verify: %d us per call, first call %d us\n", sample.name, perCall, first.Microseconds())
}

func main() {
	megabytes, _ := strconv.Atoi(os.Getenv("ZONTAN_TLS_BENCH"))
	data := make([]byte, megabytes<<20)
	key32 := make([]byte, 32)
	for i := range key32 {
		key32[i] = byte(i % 16)
	}
	nonce := key32[:12]
	block, _ := aes.NewCipher(key32[:16])
	gcm, _ := cipher.NewGCM(block)
	benchAEAD("aes-128-gcm", gcm, nonce, data)
	chacha, _ := chacha20poly1305.New(key32)
	benchAEAD("chacha20-poly1305", chacha, nonce, data)
	curve := ecdh.X25519()
	priv, _ := curve.NewPrivateKey(key32)
	peer := priv.PublicKey()
	rounds := 2000
	start := time.Now()
	for i := 0; i < rounds; i++ {
		shared, _ := priv.ECDH(peer)
		key32[0] ^= shared[0]
	}
	fmt.Printf("x25519: %d us per call\n", time.Since(start).Nanoseconds()/int64(rounds)/1000)
	for _, sample := range signatureSamples {
		benchSignature(sample)
	}
}
