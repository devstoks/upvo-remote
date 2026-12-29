// O cliente do celular contra o helper e o servidor Orbit Link reais (tests/run.sh).
import com.metallic.chiaki.orbit.*

fun waitFor(what: String, seconds: Int = 10, ready: () -> Boolean)
{
	val end = System.nanoTime() + seconds * 1_000_000_000L
	while(!ready()) { check(System.nanoTime() < end) { "não aconteceu: $what" }; Thread.sleep(50) }
	println("ok  $what")
}

class MemoryStore: OrbitStore
{
	override var host: String? = null
	override var homeKey: String? = null
	override var awayKey: String? = null
	override var linkKey: String? = null
	override var identity: String? = null
	override var localOnly = false
}

fun expect(code: String, what: String, action: () -> Unit)
{
	val got = try { action(); "nenhum erro" } catch(e: OrbitException) { e.code }
	check(got == code) { "$what: esperado $code, veio $got" }
	println("ok  $what -> $code")
}

fun main(args: Array<String>)
{
	val (ps5, code, dir, server) = args
	val store = MemoryStore()
	val steps = mutableListOf<OrbitStep>()
	fun flow() = OrbitFlow(store, { NativeLink.engine(dir, "Celular") }, { steps += it }).apply {
		linkSetup = mapOf("X-Orbit-Play-Link-Network" to "Home", "X-Orbit-Play-Link-Server" to server)
	}
	expect("address", "endereço da internet") { flow().trust("8.8.8.8", code) }
	expect("code", "código errado") { flow().trust(ps5, if(code == "000000") "000001" else "000000") }
	val user = flow().trust(ps5, code)
	println("ok  confiança: ativado=${user.activated} uso remoto=${user.remotePlayEnabled}")
	expect("not_paired", "jogar antes de parear") { flow().connect() }
	val pin = flow().pair { host, pin, account -> check(host == ps5 && account.length == 12); pin }
	check(pin.length == 8 && store.identity != null); println("ok  pareamento: PIN recebido do helper")
	val home = flow().connect(); check(!home.away && home.address == ps5); println("ok  rota em casa")
	OrbitLease(home, store.identity).apply { open(); close() }; println("ok  sessão aberta e encerrada em casa")
	flow().enableAway(); check(isKey(store.awayKey)); println("ok  jogar fora de casa ativado")
	flow().enableAway(); println("ok  ativar de novo não quebra")
	store.host = "192.168.77.77"
	val away = flow().connect(); check(away.away && away.address == "127.0.0.1"); println("ok  rota fora de casa pelo Orbit Link")
	val lease = OrbitLease(away, store.identity); lease.open(); Thread.sleep(11000); lease.close(); println("ok  sessão renovada pelo túnel")
	val identity = store.identity; store.identity = "1:AAAAAAAAAAA="
	expect("user_changed", "outro perfil no PS5") { flow().connect() }
	store.identity = identity
	val f = flow(); Thread { Thread.sleep(300); f.cancel() }.start()
	store.linkKey = "A".repeat(43) + "="
	expect("cancelled", "cancelar a busca") { f.connect() }
	val blocked = object: OrbitStore by store { override var host: String? = "192.168.50.77"; override var localOnly = true }
	val began = System.nanoTime()
	expect("local_unreachable", "modo local não procura pela internet") { OrbitFlow(blocked, { throw IllegalStateException("usou o Orbit Link") }).connect() }
	check(System.nanoTime() - began < 8_000_000_000)
	flow().disableAway(); expect("unreachable", "fora de casa desativado") { flow().connect() }

	// Amigos: este celular visita o PS5, primeiro na mesma rede e depois só com o código.
	val friend = MemoryStore()
	fun visit() = OrbitFlow(friend, { NativeLink.engine("$dir-amigo", "Celular") }, { steps += it }).apply { friendServer = server }
	expect("friend_target", "endereço da internet no PS5 de um amigo") { visit().visit("Batata", "8.8.8.8") }
	expect("friend_target", "texto que não é endereço nem código") { visit().visit("Batata", "abc") }
	expect("room_name", "nome comprido demais") { visit().visit("x".repeat(25), ps5) }
	expect("friend_refused", "amigo recusado") { visit().visit("Chato", ps5) }
	val inside = visit().visit("João Batata", ps5); check(!inside.away); println("ok  entrou na mesma rede, aprovado no PS5")
	check(OrbitHelper(ps5, inside.token).request("GET", "/v1/room/me").optString("name") == "João Batata")
	expect("room_closed", "amigo não abre o resto do PS5") { OrbitHelper(ps5, inside.token).request("GET", "/v1/link") }
	val pad = RoomChannel(ps5, inside.token).start()
	waitFor("controle próprio no PS5") { pad.connected && pad.pad == RoomChannel.Pad.LIVE }
	pad.send(PadState.of(1, 0, 255, -32767, 0, 0, 0))
	check(PadState.of(1, 0, 255, -32767, 0, 0, 0) == PadState(buttons = 0x4000, r2 = 255, leftX = 1))
	Thread.sleep(300)
	val friendPin = visit().pair(inside) { host, pin, _ -> check(host == ps5); pin }; check(friendPin.length == 8); println("ok  pareamento do amigo")
	visit().available(inside)
	visit().leaveFriend(inside); waitFor("ao sair, o controle acaba") { pad.gone }
	pad.stop()

	val owner = OrbitHelper(ps5, OrbitHelper(ps5).unlock(code))
	var invite = ""
	waitFor("código de amigo sempre à mão") { invite = owner.request("GET", "/v1/room").optString("code"); invite.isNotEmpty() }
	expect("friend_code", "código de amigo errado") { visit().visit("Batata", "ZZZZ-ZZZZ") }
	val far = visit().visit("Batata", invite.lowercase()); check(far.away && far.address == "127.0.0.1"); println("ok  entrou de longe com o código")
	val farPad = RoomChannel(far.address, far.token).start()
	waitFor("controle próprio de longe") { farPad.pad == RoomChannel.Pad.LIVE }
	fun remotePlay() = try { java.net.Socket().use { it.connect(java.net.InetSocketAddress("127.0.0.1", 9295), 1500); it.soTimeout = 2500; it.getInputStream().read() >= 0 } } catch(e: java.io.IOException) { false }
	check(!remotePlay()); println("ok  Uso Remoto fechado para o amigo sem transmissão")
	val seen = java.util.concurrent.LinkedBlockingQueue<String>()
	val screen = RoomScreen(far.address, far.token)
	var why: String? = "ainda"
	val viewer = Thread { why = screen.run(object: RoomScreen.Listener {
		override fun live() { seen += "ao vivo" }
		override fun waiting() { seen += "voltando" }
		override fun header(data: ByteArray) { seen += "cabeçalho" }
		override fun picture(data: ByteArray, whole: Boolean) { seen += if(whole) "imagem inteira" else "imagem" }
		override fun soundFormat(rate: Int, channels: Int) { seen += "formato $rate $channels" }
		override fun sound(data: ByteArray) { seen += "som" }
	}) }.apply { start() }
	waitFor("tela de longe: cabeçalho, imagem inteira e som") { seen.containsAll(listOf("ao vivo", "cabeçalho", "imagem inteira", "imagem", "som", "formato 48000 2")) }
	check(seen.first { it.startsWith("imagem") } == "imagem inteira") { "a primeira imagem precisa ser inteira" }
	val other = java.io.File(System.getProperty("ps5"), "switch-user").apply { createNewFile() }
	seen.clear(); java.io.File(System.getProperty("ps5"), "screen-cut").createNewFile()
	waitFor("o PS5 encerra a tela e ela volta sozinha") { seen.toList().let { it.contains("voltando") && it.indexOf("voltando") < it.lastIndexOf("ao vivo") && it.lastIndexOf("cabeçalho") < it.lastIndexOf("imagem inteira") } }
	other.delete()
	screen.stop(); viewer.join(5000); check(why == null) { "$why" }; println("ok  fechar a tela não é erro")
	// Whoever plays with the screen's own controller keeps the screen; without a screen, they get another
	owner.request("POST", "/v1/room/screen-0")
	val folder = java.io.File(System.getProperty("ps5")); java.io.File(folder, "screen").renameTo(java.io.File(folder, "screen-off")); java.io.File(folder, "screen-cut").createNewFile()
	waitFor("o PS5 libera o Uso Remoto") { try { owner.request("GET", "/v1/session"); true } catch(e: OrbitException) { false } }
	waitFor("e o controle continua, de outro tipo") { farPad.pad == RoomChannel.Pad.LIVE && java.io.File(folder, "pad-0").readText().startsWith("1 ") }
	check(Updates.newer("0.9.1", "0.9.0") && Updates.newer("0.10.0", "0.9.9") && Updates.newer("0.9.0", "0.9.0-beta1") && !Updates.newer("0.9.0", "0.9.0") && !Updates.newer("x", "0.9.0")); println("ok  comparação de versões")
	val farLease = OrbitLease(far, null); farLease.open()
	waitFor("Uso Remoto aberto durante a transmissão") { remotePlay() }
	farLease.close(); Thread.sleep(500); check(!remotePlay()); println("ok  e fechado de novo no fim")
	waitFor("outro código depois de usado") { owner.request("GET", "/v1/room").optString("code").let { it.isNotEmpty() && it != invite } }
	val number = owner.request("GET", "/v1/room").getJSONArray("people").getJSONObject(0).getInt("id")
	owner.request("POST", "/v1/room/$number/remove"); waitFor("expulso de longe") { farPad.gone }
	Thread.sleep(500)
	val back = visit().visit("Outra", null); check(back.away); println("ok  mesmo amigo de novo, sem outro código")
	visit().leaveFriend(back); visit().releasePorts()
	store.host = ps5; flow().enableAway(); store.host = "192.168.77.77"
	check(flow().connect().away); println("ok  o próprio PS5 fora de casa continua funcionando depois da visita")
	check(steps.containsAll(OrbitStep.values().toList() - OrbitStep.AWAY_CONNECTING)) { steps.toString() }
	println("TUDO OK"); System.exit(0)
}
fun isKey(t: String?) = t != null && t.length == 64
