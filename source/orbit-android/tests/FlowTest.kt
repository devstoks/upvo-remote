// O cliente do celular contra o helper e o servidor Orbit Link reais (tests/run.sh).
import com.metallic.chiaki.orbit.*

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
	check(steps.containsAll(OrbitStep.values().toList() - OrbitStep.AWAY_CONNECTING)) { steps.toString() }
	println("TUDO OK"); System.exit(0)
}
fun isKey(t: String?) = t != null && t.length == 64
