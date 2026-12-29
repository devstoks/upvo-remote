// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import org.json.JSONObject

/** Orbit Link's engine: runs an action with its fields and returns the JSON answer */
fun interface LinkEngine
{
	fun call(action: String, fields: Map<String, String>): JSONObject
}

/** What the phone remembers of the PS5 */
interface OrbitStore
{
	var host: String?
	/** Opens the helper on the home network */
	var homeKey: String?
	/** Opens the helper through Orbit Link */
	var awayKey: String?
	/** The PS5's key in the Orbit Link network */
	var linkKey: String?
	/** The profile that was paired, see [OrbitUser.identity] */
	var identity: String?
	/** Plays on the home network only, and never looks for the PS5 through the internet */
	var localOnly: Boolean
}

enum class OrbitStep { FINDING, TRUSTING, PREPARING, REGISTERING, LINK_PS5, LINK_PHONE, AWAY_SEARCHING, AWAY_CONNECTING, FRIEND_WAITING }

/** @param address where Remote Play and the helper answer now: the PS5, or the forwards on this phone */
class OrbitRoute(val address: String, val token: String, val away: Boolean)

/**
 * Trust, pairing and play away from home, as Orbit Play's computer app does them. Nothing here
 * uses Android, so tests/ runs it against the real helper. Calls block; cancel() ends them.
 */
class OrbitFlow(private val store: OrbitStore, private val link: () -> LinkEngine,
	private val progress: (OrbitStep) -> Unit = {}, private val helperPort: Int = OrbitHelper.PORT)
{
	companion object
	{
		const val LOOPBACK = "127.0.0.1"
		private const val HOME_TIMEOUT_MS = 2500
		private const val PAIR_READY_TIMEOUT_MS = 20000L
		private const val AWAY_TIMEOUT_MS = 30000L
		/** On mobile data the two devices can take up to a minute to find each other */
		private const val AWAY_ONLINE_TIMEOUT_MS = 60000L
		/** The server's list of who is online is only as fresh as each device's check-in */
		private const val AWAY_SETTLED_MS = 26000L
		private val LINK_KEY = Regex("[A-Za-z0-9+/_=-]{32,64}")
		private val LINK_CODE = Regex("[A-Za-z0-9-]{4,32}")
		/** Where a PS5 found with a friend code hands out its network; the computer app uses the same */
		const val PUBLIC_SERVER = "https://link.orbitplay.dev"
		private val FRIEND_CODE = Regex("[A-Z0-9]{2,8}(-[A-Z0-9]{2,8})+|[A-Z0-9]{8,16}")
		const val NAME_LENGTH = 24
		private val FORWARDS = setOf("tcp:9295", "udp:9295", "udp:9296", "udp:9297", "udp:9302", "tcp:34179")
	}

	@Volatile private var cancelled = false

	fun cancel()
	{
		cancelled = true
	}

	private fun check()
	{
		if(cancelled || Thread.currentThread().isInterrupted)
			throw OrbitException("cancelled")
	}

	private fun pause(ms: Long)
	{
		check()
		try { Thread.sleep(ms) } catch(e: InterruptedException) { throw OrbitException("cancelled") }
		check()
	}

	/** At home: finds the helper and trusts this phone */
	fun trust(host: String, code: String): OrbitUser
	{
		if(!isLanAddress(host))
			throw OrbitException("address")
		if(code.length != 6 || !code.all { it in '0'..'9' })
			throw OrbitException("code")
		progress(OrbitStep.FINDING)
		val helper = OrbitHelper(host, port = helperPort)
		helper.checkHealth()
		check()
		progress(OrbitStep.TRUSTING)
		val key = helper.unlock(code)
		if(store.host != host)
		{
			store.awayKey = null
			store.linkKey = null
			store.identity = null
		}
		store.host = host
		store.homeKey = key
		return helper.status()
	}

	/**
	 * At home: pairs with the PS5's Remote Play for the profile in the foreground.
	 * @param register the console's own registration with (address, PIN, account ID in Base64)
	 */
	fun <T> pair(register: (String, String, String) -> T): T
	{
		val host = store.host ?: throw OrbitException("state")
		return pair(OrbitRoute(host, store.homeKey ?: throw OrbitException("state"), away = false), register)
	}

	/** The same on a friend's PS5, also through Orbit Link, where the route's address is this phone's forward */
	fun <T> pair(route: OrbitRoute, register: (String, String, String) -> T): T
	{
		val host = route.address
		val helper = OrbitHelper(host, route.token, helperPort)
		progress(OrbitStep.PREPARING)
		val before = helper.status()
		if(!before.activated)
			throw OrbitException("activation_required")
		if(!before.remotePlayEnabled)
			throw OrbitException("remote_play_disabled")
		val proof = review(helper, before.identity)
		helper.request("POST", "/v1/pair", mapOf("X-Orbit-Play-Review" to proof))
		try
		{
			val deadline = System.nanoTime() + PAIR_READY_TIMEOUT_MS * 1000000
			var ready: JSONObject
			while(true)
			{
				check()
				ready = helper.request("GET", "/v1/pair")
				val state = ready.optString("state")
				if(state == "ready")
					break
				if(state != "preparing")
					throw OrbitException("expired")
				if(System.nanoTime() > deadline)
					throw OrbitException("native_timeout")
				pause(250)
			}
			if(!OrbitUser(ready).same(before))
				throw OrbitException("user_changed")
			val pin = ready.optString("pin")
			if(pin.length != 8 || !pin.all { it in '0'..'9' })
				throw OrbitException("protocol")
			progress(OrbitStep.REGISTERING)
			val result = register(host, pin, before.accountId)
			check()
			if(!helper.status().same(before))
				throw OrbitException("user_changed")
			store.identity = before.identity
			return result
		}
		finally
		{
			try { helper.request("POST", "/v1/cancel") } catch(e: OrbitException) { }
		}
	}

	private fun act(action: String, fields: Map<String, String> = mapOf()) = link().call(action, fields)

	private fun peer(status: JSONObject, key: String): JSONObject?
	{
		val peers = status.optJSONArray("peers") ?: return null
		return (0 until peers.length()).mapNotNull { peers.optJSONObject(it) }.firstOrNull { it.optString("key") == key }
	}

	/** At home: puts the PS5 and this phone in one Orbit Link network */
	fun enableAway()
	{
		val host = store.host ?: throw OrbitException("state")
		val helper = OrbitHelper(host, store.homeKey ?: throw OrbitException("state"), helperPort)
		progress(OrbitStep.LINK_PS5)
		var console = helper.request("GET", "/v1/link")
		if(!console.optBoolean("configured"))
		{
			// No server named: Orbit Play's own, as in the computer app
			helper.request("POST", "/v1/link/setup", linkSetup, timeoutMs = 25000)
			console = helper.request("GET", "/v1/link")
		}
		val device = console.optJSONObject("device") ?: throw OrbitException("protocol")
		val key = device.optString("key")
		val server = device.optString("server")
		if(!LINK_KEY.matches(key) || server.isEmpty() || server.length > 200)
			throw OrbitException("protocol")
		check()
		progress(OrbitStep.LINK_PHONE)
		var status = act("status")
		if(status.optBoolean("configured") && peer(status, key) == null)
		{
			// Of another network, or one the PS5 has left
			act("leave")
			status = act("status")
		}
		if(!status.optBoolean("configured"))
		{
			val code = helper.request("POST", "/v1/link/invite", timeoutMs = 25000).optString("code")
			if(!LINK_CODE.matches(code))
				throw OrbitException("protocol")
			if(!act("setup", mapOf("server" to server, "code" to code)).optBoolean("ok"))
				throw OrbitException("link_join")
		}
		val deadline = System.nanoTime() + 10_000_000_000
		while(peer(act("status"), key) == null)
		{
			if(System.nanoTime() > deadline)
				throw OrbitException("link_join")
			pause(300)
		}
		store.awayKey = helper.awayKey()
		store.linkKey = key
	}

	/** Set by tests to use a server of their own */
	internal var linkSetup = mapOf("X-Orbit-Play-Link-Network" to "Home")

	/** Reaches the PS5 at home if it answers there, otherwise through Orbit Link */
	fun connect(): OrbitRoute
	{
		val host = store.host ?: throw OrbitException("state")
		val homeKey = store.homeKey ?: throw OrbitException("state")
		progress(OrbitStep.FINDING)
		val home = OrbitHelper(host, homeKey, helperPort)
		try
		{
			home.checkHealth(HOME_TIMEOUT_MS)
			checkUser(home.status())
			return OrbitRoute(host, homeKey, away = false)
		}
		catch(e: OrbitException)
		{
			if(e.code == "unreachable" && store.localOnly)
				throw OrbitException("local_unreachable")
			// Another network can have a device of its own at the PS5's address
			if(store.localOnly || e.code != "unreachable" && e.code != "protocol" || store.linkKey == null)
				throw e
		}
		check()
		return connectAway(store.linkKey!!, store.awayKey ?: throw OrbitException("state"))
	}

	private fun checkUser(user: OrbitUser)
	{
		if(store.identity == null)
			throw OrbitException("not_paired")
		if(user.identity != store.identity)
			throw OrbitException("user_changed")
	}

	private fun connectAway(key: String, awayKey: String): OrbitRoute
	{
		reach(key)
		val helper = OrbitHelper(LOOPBACK, awayKey, helperPort)
		answering { checkUser(helper.status()) }
		return OrbitRoute(LOOPBACK, awayKey, away = true)
	}

	/** Waits for a path to the PS5 with this key, then forwards its ports to this phone */
	private fun reach(key: String)
	{
		progress(OrbitStep.AWAY_SEARCHING)
		val started = System.nanoTime()
		var connecting = false
		while(true)
		{
			check()
			val status = act("status")
			val peer = peer(status, key)
			val online = peer?.optBoolean("online") == true
			if(online && peer?.optString("path") in listOf("direct", "relay"))
				break
			if(online && !connecting)
			{
				connecting = true
				progress(OrbitStep.AWAY_CONNECTING)
			}
			val waited = (System.nanoTime() - started) / 1000000
			val server = status.optJSONObject("server")?.optString("state")
			if(!status.optBoolean("configured") || server == "removed" || waited >= AWAY_SETTLED_MS && server == "connected" && peer == null)
				throw OrbitException("link_removed")
			if(waited >= AWAY_SETTLED_MS && server == "connected" && !online)
				throw OrbitException("away_offline")
			if(waited >= if(online) AWAY_ONLINE_TIMEOUT_MS else AWAY_TIMEOUT_MS)
				throw OrbitException(if(online) "away_blocked" else "away_unreachable")
			pause(200)
		}
		forward(key)
	}

	private fun answering(action: () -> Unit)
	{
		// The tunnel can take a moment to carry its first connection
		for(attempt in 0..23)
		{
			try
			{
				action()
				return
			}
			catch(e: OrbitException)
			{
				if(e.code != "unreachable" || attempt == 23)
					throw e
			}
			pause(300)
		}
		throw OrbitException("unreachable")
	}

	private fun forward(key: String)
	{
		fun missing(): Set<String>
		{
			val forwards = act("status").optJSONArray("forwards") ?: return FORWARDS
			return FORWARDS - (0 until forwards.length()).mapNotNull { forwards.optJSONObject(it) }
				.filter { it.optString("peer") == key && (it.isNull("error") || it.optString("error").isEmpty()) }
				.map { it.optString("protocol") + ":" + it.optInt("port") }
		}
		// The shared screen's datagrams. Without this forward, its connection carries the picture.
		val forwards = act("status").optJSONArray("forwards")
		if((0 until (forwards?.length() ?: 0)).mapNotNull { forwards?.optJSONObject(it) }
				.none { it.optString("peer") == key && it.optString("protocol") == "udp" && it.optInt("port") == OrbitHelper.PORT })
			act("add-forward", mapOf("peer" to key, "protocol" to "udp", "port" to OrbitHelper.PORT.toString()))
		if(missing().isEmpty())
			return
		act("add-forward", mapOf("peer" to key, "preset" to "remote-play"))
		val deadline = System.nanoTime() + 3_000_000_000
		while(missing().isNotEmpty())
		{
			if(System.nanoTime() > deadline)
				throw OrbitException("link_ports")
			pause(100)
		}
	}

	/**
	 * Asks to join a friend's PS5 and waits for the answer there.
	 * @param target the PS5's address, on the same network, or a friend code; null to go back to the last one reached with a code
	 * @return the way in: its token is this visit's, and ends with it
	 */
	fun visit(name: String, target: String?): OrbitRoute
	{
		val typed = target?.filterNot { it.isWhitespace() }?.uppercase()
		val lan = typed != null && typed.all { it in '0'..'9' || it == '.' }
		if(lan && !isLanAddress(typed!!) || typed != null && !lan && !FRIEND_CODE.matches(typed))
			throw OrbitException("friend_target")
		if(name.isBlank() || name.length > NAME_LENGTH)
			throw OrbitException("room_name")
		progress(OrbitStep.FINDING)
		val address = if(lan) typed!! else LOOPBACK
		if(!lan)
			join(typed)
		val helper = OrbitHelper(address, port = helperPort)
		if(lan) helper.checkHealth() else answering { helper.checkHealth() }
		val ticket = try
		{
			helper.request("POST", "/v1/room/ask", mapOf("X-Upvo-Name" to percent(name.trim()))).optString("ticket")
		}
		catch(e: OrbitException)
		{
			// Helpers before the friends ask for a trusted device here
			throw if(e.code == "locked" || e.code == "route") OrbitException("friend_old") else e
		}
		if(!isToken(ticket))
			throw OrbitException("protocol")
		helper.token = ticket
		progress(OrbitStep.FRIEND_WAITING)
		var misses = 0
		try
		{
			while(true)
			{
				try
				{
					if(helper.request("GET", "/v1/room/me").optString("state") == "in")
						break
					misses = 0
				}
				catch(e: OrbitException)
				{
					if(e.code == "room_gone")
						throw OrbitException("friend_refused")
					if(e.code != "unreachable" || ++misses > 5)
						throw e
				}
				pause(400)
			}
		}
		catch(e: OrbitException)
		{
			if(e.code == "cancelled")
				leaveFriend(OrbitRoute(address, ticket, !lan))
			throw e
		}
		store.host = if(lan) address else null
		store.homeKey = ticket
		store.awayKey = ticket
		return OrbitRoute(address, ticket, away = !lan)
	}

	/** Throws "busy" when somebody else has this PS5's picture */
	fun available(route: OrbitRoute)
	{
		review(OrbitHelper(route.address, route.token, helperPort), null)
	}

	fun leaveFriend(route: OrbitRoute)
	{
		try { OrbitHelper(route.address, route.token, helperPort).request("POST", "/v1/room/leave", timeoutMs = 3000) } catch(e: OrbitException) { }
	}

	/** Into the network of a friend's PS5 with its code, or, without one, back into the last */
	private fun join(code: String?)
	{
		if(code != null)
		{
			if(act("status").optBoolean("configured"))
				act("leave")
			store.linkKey = null
			if(!act("setup", mapOf("server" to friendServer, "code" to code)).optBoolean("ok"))
				throw OrbitException("friend_code")
			val deadline = System.nanoTime() + 15_000_000_000
			while(store.linkKey == null)
			{
				val peers = act("status").optJSONArray("peers")
				store.linkKey = (0 until (peers?.length() ?: 0)).mapNotNull { peers!!.optJSONObject(it) }
					.firstOrNull { it.optString("kind") == "ps5" }?.optString("key")?.takeIf { LINK_KEY.matches(it) }
				if(store.linkKey == null && System.nanoTime() > deadline)
					throw OrbitException("friend_code")
				pause(300)
			}
		}
		reach(store.linkKey ?: throw OrbitException("friend_code"))
	}

	/** Set by tests to use a server of their own */
	internal var friendServer = PUBLIC_SERVER

	/** This phone's ports for Remote Play go to one PS5 at a time: another network's engine gives them up */
	fun releasePorts()
	{
		val forwards = act("status").optJSONArray("forwards") ?: return
		(0 until forwards.length()).mapNotNull { forwards.optJSONObject(it)?.optString("peer") }.toSet()
			.forEach { act("remove-forward", mapOf("peer" to it, "all" to "true")) }
	}

	private fun percent(text: String) = text.toByteArray(Charsets.UTF_8).joinToString("") { "%%%02X".format(it.toInt() and 0xff) }

	/** At home this also removes the phone from the PS5's network */
	fun disableAway()
	{
		act("leave")
		store.awayKey = null
		store.linkKey = null
	}
}

private fun review(helper: OrbitHelper, identity: String?): String
{
	// The helper takes a moment to finish a pairing or stream that just ended
	val deadline = System.nanoTime() + 4_000_000_000
	var session: JSONObject? = null
	while(session == null)
	{
		try
		{
			session = helper.request("GET", "/v1/session")
		}
		catch(e: OrbitException)
		{
			if(e.code != "busy" || System.nanoTime() > deadline)
				throw e
			try { Thread.sleep(200) } catch(e: InterruptedException) { throw OrbitException("cancelled") }
		}
	}
	if(identity != null && OrbitUser(session).identity != identity)
		throw OrbitException("user_changed")
	return session.optString("proof").also {
		if(!isToken(it))
			throw OrbitException("protocol")
	}
}

/**
 * The helper's lease for a stream: while it is renewed, the PS5 keeps Remote Play allowed for
 * the profile. The helper ends a lease by itself 45 s after its last renewal.
 */
class OrbitLease(route: OrbitRoute, private val identity: String?, helperPort: Int = OrbitHelper.PORT)
{
	companion object
	{
		private const val RENEW_MS = 10000L
	}

	private val helper = OrbitHelper(route.address, route.token, helperPort)
	private var proof: String? = null
	private var renewing: Thread? = null

	/** Blocks */
	@Synchronized fun open()
	{
		if(proof != null)
			return
		val proof = review(helper, identity)
		if(helper.request("POST", "/v1/session", mapOf("X-Orbit-Play-Review" to proof)).optString("state") != "active")
			throw OrbitException("protocol")
		this.proof = proof
		renewing = Thread({
			try
			{
				while(true)
				{
					Thread.sleep(RENEW_MS)
					// One lost renewal is no reason to end the stream: the lease lasts four of them
					try { helper.request("POST", "/v1/session", mapOf("X-Orbit-Play-Review" to proof)) } catch(e: OrbitException) { }
				}
			}
			catch(e: InterruptedException) { }
		}, "Orbit lease").apply { isDaemon = true; start() }
	}

	/** Blocks */
	@Synchronized fun close()
	{
		val proof = proof ?: return
		this.proof = null
		renewing?.interrupt()
		renewing = null
		try { helper.request("POST", "/v1/session/end", mapOf("X-Orbit-Play-Review" to proof)) } catch(e: OrbitException) { }
	}
}
