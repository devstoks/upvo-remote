// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.content.Context
import android.util.Base64
import android.util.Log
import com.metallic.chiaki.R
import com.metallic.chiaki.lib.ChiakiLog
import com.metallic.chiaki.lib.CreateError
import com.metallic.chiaki.lib.Regist
import com.metallic.chiaki.lib.RegistEvent
import com.metallic.chiaki.lib.RegistEventSuccess
import com.metallic.chiaki.lib.RegistHost
import com.metallic.chiaki.lib.RegistInfo
import com.metallic.chiaki.lib.Target
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

private const val REGISTER_TIMEOUT_S = 35L

/** The console's own Remote Play registration, by Chiaki. Blocks. */
fun registerConsole(address: String, pin: String, account: String): RegistHost
{
	val events = ArrayBlockingQueue<RegistEvent>(1)
	val log = ChiakiLog(ChiakiLog.Level.ERROR.value) { _, text -> Log.e("Orbit", text) }
	val regist = try
	{
		Regist(RegistInfo(Target.PS5_1, address, false, null, Base64.decode(account, Base64.DEFAULT), pin.toInt()), log) { events.offer(it) }
	}
	catch(e: CreateError)
	{
		throw OrbitException("register")
	}
	try
	{
		return when(val event = events.poll(REGISTER_TIMEOUT_S, TimeUnit.SECONDS))
		{
			is RegistEventSuccess -> event.host
			null -> throw OrbitException("native_timeout")
			else -> throw OrbitException("register")
		}
	}
	finally
	{
		regist.stop()
		regist.dispose()
	}
}

fun errorText(context: Context, code: String): String = when(code)
{
	"cancelled" -> ""
	"unreachable" -> context.getString(R.string.orbit_error_unreachable)
	"local_unreachable" -> context.getString(R.string.orbit_error_local)
	"protocol" -> context.getString(R.string.orbit_error_protocol)
	"address" -> context.getString(R.string.orbit_error_address)
	"code" -> context.getString(R.string.orbit_error_code)
	"rate_limit" -> context.getString(R.string.orbit_error_rate_limit)
	"locked", "not_paired", "state" -> context.getString(R.string.orbit_error_locked)
	"inactive" -> context.getString(R.string.orbit_error_inactive)
	"activation_required", "remote_play_disabled", "recovery_required" -> context.getString(R.string.orbit_error_account)
	"user_changed", "session_expired" -> context.getString(R.string.orbit_error_user_changed)
	"busy", "streaming" -> context.getString(R.string.orbit_error_busy)
	"register" -> context.getString(R.string.orbit_error_register)
	"expired", "native_timeout" -> context.getString(R.string.orbit_error_timeout)
	"link_refused", "link_join", "link_busy", "link_unavailable" -> context.getString(R.string.orbit_error_link_setup)
	"link_removed" -> context.getString(R.string.orbit_error_link_removed)
	"away_offline" -> context.getString(R.string.orbit_error_away_offline)
	"away_blocked" -> context.getString(R.string.orbit_error_away_blocked)
	"away_unreachable" -> context.getString(R.string.orbit_error_away_unreachable)
	"link_ports" -> context.getString(R.string.orbit_error_link_ports)
	"link_failed" -> context.getString(R.string.orbit_error_link_failed)
	"friend_target" -> context.getString(R.string.friend_error_target)
	"room_name" -> context.getString(R.string.friend_error_name)
	"friend_code" -> context.getString(R.string.friend_error_code)
	"friend_old" -> context.getString(R.string.friend_error_old)
	"friend_refused" -> context.getString(R.string.friend_error_refused)
	"room_wait", "room_full" -> context.getString(R.string.friend_error_wait)
	else -> context.getString(R.string.orbit_error_other, code)
}
