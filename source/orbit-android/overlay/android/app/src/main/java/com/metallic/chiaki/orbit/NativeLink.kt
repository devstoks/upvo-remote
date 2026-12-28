// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import org.json.JSONException
import org.json.JSONObject

/** Orbit Link, built from link/crates/link-android. It runs until the app's process ends. */
object NativeLink
{
	private val library by lazy { System.loadLibrary("orbit_link") }

	@JvmStatic private external fun start(dir: String, name: String): Boolean
	@JvmStatic private external fun call(action: String, fields: Array<String>): String?

	/** Starts Orbit Link, if it isn't running, with its files in dir */
	fun engine(dir: String, name: String): LinkEngine
	{
		val started = try { library; start(dir, name) } catch(e: UnsatisfiedLinkError) { false }
		if(!started)
			throw OrbitException("link_failed")
		return LinkEngine { action, fields ->
			val answer = call(action, fields.flatMap { listOf(it.key, it.value) }.toTypedArray()) ?: throw OrbitException("link_failed")
			try { JSONObject(answer) } catch(e: JSONException) { throw OrbitException("link_failed") }
		}
	}
}
