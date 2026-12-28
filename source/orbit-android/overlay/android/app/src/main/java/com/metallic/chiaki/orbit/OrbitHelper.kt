// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import org.json.JSONException
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.io.InputStream
import java.net.InetSocketAddress
import java.net.Socket

/** @param code of the helper's protocol, or one of this app's own (see OrbitMessages) */
class OrbitException(val code: String): Exception(code)

private const val TOKEN_LENGTH = 64

internal fun isToken(text: String) = text.length == TOKEN_LENGTH && text.all { it in '0'..'9' || it in 'a'..'f' }

/** The PS5's home address: the app only ever contacts a private IPv4 address directly */
fun isLanAddress(text: String): Boolean
{
	val parts = text.split('.')
	if(parts.size != 4 || parts.any { it.isEmpty() || it.length > 3 || !it.all { c -> c in '0'..'9' } })
		return false
	val (a, b, c, d) = parts.map { it.toInt() }
	if(b > 255 || c > 255 || d > 255)
		return false
	return a == 10 || a == 172 && b in 16..31 || a == 192 && b == 168
}

/**
 * The PS5 helper's local protocol, revision 3 (ps5/docs/protocol.md). Calls block.
 * Plain sockets, as Android blocks unencrypted HTTP in its own clients; away from home
 * the same requests go through Orbit Link's encrypted connection.
 */
class OrbitHelper(private val address: String, var token: String = "", private val port: Int = PORT)
{
	companion object
	{
		const val PORT = 34179
		const val PROTOCOL = 3
		private const val LIMIT = 65536
	}

	fun request(method: String, path: String, headers: Map<String, String> = mapOf(), timeoutMs: Int = 6000): JSONObject
	{
		val lines = mutableListOf("$method $path HTTP/1.1", "Host: $address:$port", "X-Orbit-Play-Client: 1", "Connection: close")
		if(token.isNotEmpty())
			lines += "Authorization: Bearer $token"
		headers.forEach { (name, value) ->
			if(value.any { it < ' ' || it > '~' })
				throw OrbitException("protocol")
			lines += "$name: $value"
		}
		val response = try
		{
			Socket().use { socket ->
				socket.soTimeout = timeoutMs
				socket.connect(InetSocketAddress(address, port), timeoutMs)
				socket.getOutputStream().apply {
					write((lines.joinToString("\r\n") + "\r\n\r\n").toByteArray(Charsets.US_ASCII))
					flush()
				}
				readAll(socket.getInputStream())
			}
		}
		catch(e: IOException)
		{
			throw OrbitException("unreachable")
		}
		val separator = response.indexOf("\r\n\r\n")
		val status = Regex("HTTP/1\\.[01] ([1-5][0-9]{2})[ \r]").find(response)?.takeIf { it.range.first == 0 }?.groupValues?.get(1)?.toInt()
		if(separator < 0 || status == null)
			throw OrbitException(if(response.isEmpty()) "unreachable" else "protocol")
		val body = try { JSONObject(response.substring(separator + 4)) } catch(e: JSONException) { throw OrbitException("protocol") }
		if(status >= 400)
			throw OrbitException(if(path.startsWith("/v1/link") && body.has("ok")) "link_refused" else body.optString("code", "helper"))
		return body
	}

	private fun readAll(input: InputStream): String
	{
		val out = ByteArrayOutputStream()
		val buffer = ByteArray(4096)
		while(true)
		{
			val n = input.read(buffer)
			if(n < 0)
				break
			out.write(buffer, 0, n)
			if(out.size() > LIMIT)
				throw OrbitException("protocol")
		}
		return String(out.toByteArray(), Charsets.UTF_8)
	}

	/** Throws unless a helper this app understands answers */
	fun checkHealth(timeoutMs: Int = 6000)
	{
		val health = request("GET", "/v1/health", timeoutMs = timeoutMs)
		if(health.optString("app") != "orbit-play" || health.optInt("protocol") != PROTOCOL)
			throw OrbitException("protocol")
	}

	/** Trusts this phone with the six digits on the PS5, and returns a key that outlives the helper's restarts */
	fun unlock(code: String): String
	{
		token = ""
		token = request("POST", "/v1/unlock", mapOf("X-Orbit-Play-Code" to code)).optString("token")
		if(!isToken(token))
			throw OrbitException("protocol")
		return key("/v1/trust/key").also { token = it }
	}

	private fun key(path: String) = request("POST", path).optString("key").also {
		if(!isToken(it))
			throw OrbitException("protocol")
	}

	/** A key that opens the helper through Orbit Link only */
	fun awayKey() = key("/v1/link/key")

	fun status() = OrbitUser(request("GET", "/v1/status"))
}

/** The PS5 profile in the foreground */
class OrbitUser(json: JSONObject)
{
	val name: String = json.optString("user")
	val accountId: String = json.optString("account_id")
	val userId: Int = json.optInt("user_id", -1)
	val activated = json.optBoolean("activated")
	val remotePlayEnabled = json.optBoolean("remote_play_enabled")

	init
	{
		// Base64 of 8 bytes
		if(!Regex("[A-Za-z0-9+/]{11}=").matches(accountId) || userId < 0)
			throw OrbitException("protocol")
	}

	/** Whether both are the same profile with the same account */
	fun same(other: OrbitUser) = identity == other.identity
	val identity get() = "$userId:$accountId"
}
