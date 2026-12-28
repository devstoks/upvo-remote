// SPDX-License-Identifier: AGPL-3.0-only

package com.metallic.chiaki.orbit

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities

/**
 * Keeps the app on the network the PS5 is on. A Wi-Fi without internet is not Android's choice
 * for apps: it sends their connections over mobile data, where the PS5 does not exist.
 */
object OrbitNetwork
{
	/** Sends everything this app opens from now on over Wi-Fi or a cable. False without either, as
	 * when the phone itself is the PS5's hotspot; the system's own choice then stays. */
	@Suppress("DEPRECATION")
	fun useLocal(context: Context): Boolean
	{
		val manager = manager(context) ?: return false
		val local = manager.allNetworks.firstOrNull { isLocal(manager, it) }
		return manager.bindProcessToNetwork(local) && local != null
	}

	/** Back to the network Android chooses, as playing away from home needs */
	fun useAny(context: Context)
	{
		manager(context)?.bindProcessToNetwork(null)
	}

	private fun manager(context: Context) = context.applicationContext.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager

	private fun isLocal(manager: ConnectivityManager, network: Network): Boolean
	{
		val capabilities = manager.getNetworkCapabilities(network) ?: return false
		return !capabilities.hasTransport(NetworkCapabilities.TRANSPORT_VPN) &&
			(capabilities.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || capabilities.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET))
	}
}
